import re
import time

from django.db import IntegrityError, transaction
from django.db.models import Prefetch
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response

from apps.audit.services import record
from apps.chat import services, stream, tools
from apps.chat.models import ACTIVE, Conversation, FileUse, Message, Role, ToolCall
from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.core.db import activate_scope, data_scope
from apps.knowledge.models import Chunk, Document
from apps.knowledge.models import Status as FileStatus
from apps.memory.models import MemoryItem
from apps.policy import gate
from apps.policy.views import ActionSerializer

CONNECTION_SECONDS = 120


class ReplyInProgress(exceptions.APIException):
    status_code = 409
    default_detail = "Aguarde a resposta atual terminar ou interrompa-a."
    default_code = "reply_in_progress"


class ConversationSerializer(serializers.ModelSerializer):
    context = serializers.SlugRelatedField(slug_field="slug", read_only=True)

    class Meta:
        model = Conversation
        fields = ["id", "title", "context", "updated_at"]
        read_only_fields = ["id", "updated_at"]


class UsedMemorySerializer(serializers.ModelSerializer):
    class Meta:
        model = MemoryItem
        fields = ["id", "kind", "text", "origin", "origin_conversation", "created_at"]


class UsedFileSerializer(serializers.Serializer):
    number = serializers.IntegerField()
    document = serializers.UUIDField(source="chunk.document_id")
    name = serializers.CharField(source="chunk.document.name")
    position = serializers.IntegerField(source="chunk.position")
    page = serializers.IntegerField(source="chunk.page")


class ToolCallSerializer(serializers.ModelSerializer):
    action = serializers.SerializerMethodField()
    options = serializers.SerializerMethodField()

    class Meta:
        model = ToolCall
        fields = [
            "id",
            "tool",
            "label",
            "arguments",
            "ok",
            "result",
            "duration_ms",
            "action",
            "options",
        ]

    def get_action(self, call):
        return call.action and ActionSerializer(call.action).data

    def get_options(self, call):
        """Só o que se mostra. Depois da escolha, fica apenas o pedido."""
        return [] if call.action_id else [option["preview"] for option in call.options]


class AttachmentSerializer(serializers.Serializer):
    document = serializers.UUIDField(source="document_id")
    name = serializers.CharField(source="document.name")


class MessageSerializer(serializers.ModelSerializer):
    attachments = AttachmentSerializer(many=True, read_only=True)
    memories = serializers.SerializerMethodField()
    files = UsedFileSerializer(source="file_uses", many=True, read_only=True)
    tools = ToolCallSerializer(source="tool_calls", many=True, read_only=True)

    class Meta:
        model = Message
        fields = [
            "id",
            "role",
            "status",
            "content",
            "model",
            "error",
            "created_at",
            "attachments",
            "memories",
            "files",
            "tools",
        ]

    def get_memories(self, message):
        uses = message.memory_uses.all()
        return UsedMemorySerializer([use.memory for use in uses], many=True).data


class QuestionSerializer(serializers.Serializer):
    content = serializers.CharField(max_length=20_000)
    client_id = serializers.UUIDField(required=False)
    attachments = serializers.ListField(
        child=serializers.UUIDField(), max_length=services.ATTACHED_FILES, default=list
    )

    def validate_attachments(self, codes):
        """O escopo já é o do contexto da conversa: um arquivo de outro não é encontrado."""
        found = Document.objects.in_bulk(codes)
        for code in codes:
            document = found.get(code)
            if document is None:
                raise serializers.ValidationError("Um dos arquivos não existe mais.")
            if document.status != FileStatus.READY:
                raise serializers.ValidationError(
                    f"{document.name}: {document.get_status_display().lower()}."
                )
            if not document.use_in_chat:
                raise serializers.ValidationError(
                    f'{document.name} está com "Usar no chat" desligado em Arquivos.'
                )
        return list(found.values())


def _used_files():
    chunks = Chunk.objects.select_related("document").defer("embedding", "words", "text")
    uses = FileUse.objects.prefetch_related(Prefetch("chunk", chunks))
    return Prefetch("file_uses", uses)


def _sent(request) -> Message | None:
    """A pergunta que este mesmo envio já gravou, quando só a confirmação se perdeu."""
    code = serializers.UUIDField(required=False, allow_null=True)
    code = code.run_validation(request.data.get("client_id"))
    known = code and Message.objects.select_related("conversation").filter(client_id=code).first()
    return known or None


def _question(request) -> tuple[str, dict]:
    serializer = QuestionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    return data["content"], {
        "documents": data["attachments"],
        "client_id": data.get("client_id"),
    }


class ChatView(ScopedAPIView):
    def conversation(self, pk) -> Conversation:
        """Localiza a conversa e restringe o restante da requisição ao contexto dela."""
        found = get_object_or_404(Conversation.objects.select_related("context"), pk=pk)
        activate_scope(self.request.user.pk, found.context_id)
        return found


class ConversationListView(ChatView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.context = get_object_or_404(Context, slug=kwargs["slug"])
        activate_scope(request.user.pk, self.context.pk)

    def get(self, request, slug):
        recent = Conversation.objects.select_related("context")[:100]
        return Response(ConversationSerializer(recent, many=True).data)

    def post(self, request, slug):
        if known := _sent(request):
            return Response(ConversationSerializer(known.conversation).data)
        text, sent = _question(request)
        try:
            with transaction.atomic():
                conversation, _ = services.start(self.context, text, **sent)
        except IntegrityError as exc:
            raise ReplyInProgress() from exc
        return Response(ConversationSerializer(conversation).data, status=201)


class ConversationView(ChatView):
    def get(self, request, pk):
        conversation = self.conversation(pk)
        messages = conversation.messages.prefetch_related(
            "attachments__document",
            "memory_uses__memory",
            _used_files(),
            "tool_calls__action__context",
        )
        messages = [services.fail_if_lost(m) for m in messages]
        return Response(
            {
                **ConversationSerializer(conversation).data,
                "messages": MessageSerializer(messages, many=True).data,
            }
        )

    def patch(self, request, pk):
        serializer = ConversationSerializer(self.conversation(pk), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        conversation = self.conversation(pk)
        for message in conversation.messages.filter(status__in=ACTIVE):
            stream.request_stop(message.pk)
        context_id = conversation.context_id
        conversation.delete()
        record(
            "chat.conversa_excluida",
            request=request._request,
            user_id=request.user.pk,
            context_id=context_id,
            target=str(pk),
        )
        return Response(status=204)


class MessagesView(ChatView):
    def post(self, request, pk):
        conversation = self.conversation(pk)
        if known := _sent(request):
            reply = conversation.messages.filter(
                role=Role.ASSISTANT, created_at__gte=known.created_at
            ).first()
            return Response(MessageSerializer([known, reply], many=True).data)
        text, sent = _question(request)
        for message in conversation.messages.filter(status__in=ACTIVE):
            services.fail_if_lost(message)
        try:
            with transaction.atomic():
                created = services.ask(conversation, text, **sent)
        except IntegrityError as exc:
            raise ReplyInProgress() from exc
        return Response(MessageSerializer(created, many=True).data, status=201)


class StopView(ScopedAPIView):
    def post(self, request, pk):
        message = get_object_or_404(Message, pk=pk, status__in=ACTIVE)
        stream.request_stop(message.pk)
        return Response(status=202)


class ChooseView(ScopedAPIView):
    """O dono escolhe uma das opções de um pedido ambíguo."""

    def post(self, request, pk):
        found = ToolCall.objects.select_for_update(of=["self"]).select_related("context")
        call = get_object_or_404(found.exclude(options=[]), pk=pk)
        position = serializers.IntegerField().run_validation(request.data.get("option"))
        try:
            action = tools.choose(call, position, request._request)
        except gate.Refused as cause:
            raise exceptions.ValidationError({"detail": str(cause)}) from cause
        return Response(ActionSerializer(action).data)


class EventsView(ScopedAPIView):
    """Resposta em tempo real (Server-Sent Events), com retomada por `Last-Event-ID`."""

    def perform_content_negotiation(self, request, force=False):
        return JSONRenderer(), JSONRenderer.media_type

    def get(self, request, pk):
        message = get_object_or_404(Message, pk=pk)
        last_id = request.headers.get("Last-Event-ID", "")
        if not re.fullmatch(r"\d{1,20}-\d{1,20}", last_id):
            last_id = "0"
        response = StreamingHttpResponse(
            _events(request.user.pk, message.pk, last_id), content_type="text/event-stream"
        )
        response["Cache-Control"] = "no-store"
        response["X-Accel-Buffering"] = "no"
        return response


def _events(owner_id, message_id, last_id):
    yield "retry: 1000\n\n"
    deadline = time.monotonic() + CONNECTION_SECONDS
    # Ao fim do prazo a conexão fecha e o navegador retoma sozinho, já com a sessão reconferida.
    while time.monotonic() < deadline:
        entries = stream.read(message_id, last_id, block_ms=5000)
        for last_id, entry in entries:
            yield f"id: {last_id}\nevent: {entry['event']}\ndata: {entry['data']}\n\n"
            if entry["event"] == "done":
                return
        if entries:
            continue
        with data_scope(owner_id):
            message = Message.objects.filter(pk=message_id).first()
            finished = message is None or services.fail_if_lost(message).status not in ACTIVE
        if finished:
            yield 'event: done\ndata: ""\n\n'
            return
        yield ": aguardando\n\n"
