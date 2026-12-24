from datetime import timedelta

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import exceptions, serializers
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.agenda.models import Event, between
from apps.ai import costs
from apps.contexts.models import AutonomyLevel, Context
from apps.core.api import ScopedAPIView
from apps.core.db import activate_scope
from apps.meetings import export, preparation, reading, services, transcript
from apps.meetings.models import ACTIVE, Item, Meeting, Status, Transcript, visible
from apps.notion import services as notion


class Conflict(exceptions.APIException):
    status_code = 409
    default_code = "meeting_changed"


def _texts(size: int, count: int):
    return serializers.ListField(
        child=serializers.CharField(max_length=size), max_length=count, required=False
    )


class MeetingSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.slug", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    event = serializers.PrimaryKeyRelatedField(
        queryset=Event.objects.none(), required=False, allow_null=True
    )
    participants = _texts(120, 60)
    agenda = _texts(300, 30)
    topics = _texts(200, 30)

    class Meta:
        model = Meeting
        fields = [
            "id",
            "context",
            "event",
            "title",
            "starts_at",
            "participants",
            "agenda",
            "topics",
            "status",
            "status_label",
            "reason",
            "version",
            "total_lines",
            "read_lines",
            "approved_at",
        ]
        read_only_fields = [
            "status",
            "reason",
            "version",
            "total_lines",
            "read_lines",
            "approved_at",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Avaliado por requisição: o isolamento do banco limita ao contexto atual.
        self.fields["event"].queryset = Event.objects.all()


class ItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = Item
        fields = [
            "id",
            "kind",
            "text",
            "responsible",
            "due_date",
            "due_words",
            "line",
            "quote",
            "edited",
            "task",
            "memory",
        ]
        read_only_fields = ["due_words", "line", "quote", "edited", "task", "memory"]


def _detail(meeting: Meeting) -> dict:
    spoken = Transcript.objects.filter(meeting=meeting).values("name", "consent_at").first()
    unread = meeting.read_lines < meeting.total_lines
    return {
        **MeetingSerializer(meeting).data,
        "items": ItemSerializer(meeting.items.all(), many=True).data,
        "transcript": spoken,
        "coverage": export.coverage(meeting) if meeting.status not in ACTIVE else "",
        "budget_usd": str(meeting.budget_usd),
        "spent_usd": costs.total(meeting.pk),
        "ai": reading.destination(meeting.context),
        "document": meeting.document_id,
        "destinations": [
            {"id": str(source.pk), "name": str(source)}
            for source in notion.writable(meeting.context)
        ]
        if meeting.context.autonomy_level >= AutonomyLevel.COPILOT
        else [],
        "can": {
            "read": bool(spoken) and unread and meeting.status in (Status.OPEN, Status.REVIEW),
            "cancel": meeting.status == Status.READING,
        },
    }


class MeetingsView(ScopedAPIView):
    def handle_exception(self, exc):
        if isinstance(exc, services.Changed):
            exc = Conflict(str(exc))
        elif isinstance(exc, services.Refused):
            exc = exceptions.ValidationError({"detail": str(exc)})
        return super().handle_exception(exc)

    def find(self, pk, lock: bool = True) -> Meeting:
        """Restringe o restante da requisição ao contexto da reunião. Trava para alterar."""
        found = visible()
        if lock:
            found = found.select_for_update(of=["self"])
        meeting = get_object_or_404(found, pk=pk)
        activate_scope(self.request.user.pk, meeting.context_id)
        return meeting

    def body(self, kind, *args, **options) -> dict:
        serializer = kind(*args, data=self.request.data, **options)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def answer(self, pk, status=200) -> Response:
        return Response(_detail(self.find(pk, lock=False)), status=status)


class MeetingListView(MeetingsView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.context = get_object_or_404(Context, slug=kwargs["slug"])
        activate_scope(request.user.pk, self.context.pk)

    def get(self, request, slug):
        now = timezone.now()
        near = between(now - timedelta(days=7), now + timedelta(days=30)).filter(all_day=False)
        return Response(
            {
                "allowed": not self.context.is_blocked,
                "items": MeetingSerializer(visible()[:100], many=True).data,
                "events": near.values("id", "title", "starts_at"),
            }
        )

    def post(self, request, slug):
        data = self.body(MeetingSerializer)
        meeting = services.create(self.context, data, request._request)
        return self.answer(meeting.pk, 201)


class MeetingView(MeetingsView):
    def get(self, request, pk):
        return self.answer(pk)

    def patch(self, request, pk):
        meeting = self.find(pk)
        services.update(meeting, self.body(MeetingSerializer, meeting, partial=True))
        return self.answer(pk)

    def delete(self, request, pk):
        services.delete(self.find(pk), request._request)
        return Response(status=204)


class PreparationView(MeetingsView):
    def get(self, request, pk):
        return Response(preparation.prepare(self.find(pk, lock=False)))


class TranscriptSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=transcript.MAX_CHARS, required=False)
    file = serializers.FileField(required=False)
    consent = serializers.BooleanField()

    def validate_consent(self, value):
        if not value:
            raise serializers.ValidationError("Confirme que você tem autorização para usar.")
        return value

    def validate_file(self, value):
        kind = value.name.rpartition(".")[2].lower()
        if kind not in transcript.KINDS:
            raise serializers.ValidationError("Use um arquivo .vtt, .srt, .txt ou .md.")
        if value.size > transcript.MAX_BYTES:
            raise serializers.ValidationError("O arquivo passa de 2 MB.")
        return value

    def validate(self, data):
        if bool(data.get("text")) == bool(data.get("file")):
            raise serializers.ValidationError("Cole o texto ou escolha um arquivo.")
        return data


class TranscriptView(MeetingsView):
    parser_classes = [JSONParser, MultiPartParser]

    def get(self, request, pk):
        spoken = get_object_or_404(Transcript, meeting=self.find(pk, lock=False))
        return Response({"name": spoken.name, "lines": spoken.lines})

    def post(self, request, pk):
        data = self.body(TranscriptSerializer)
        name, text = "Texto colado", data.get("text")
        if sent := data.get("file"):
            name, text = sent.name, transcript.decode(sent.read())
        services.import_transcript(self.find(pk), name, text, request._request)
        return self.answer(pk, 201)

    def delete(self, request, pk):
        services.remove_transcript(self.find(pk), request._request)
        return self.answer(pk)


class ReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Meeting
        fields = ["budget_usd"]
        extra_kwargs = {"budget_usd": {"required": False}}


class ReadView(MeetingsView):
    def post(self, request, pk):
        budget = self.body(ReadSerializer).get("budget_usd")
        services.start(self.find(pk), budget, request._request)
        return self.answer(pk, 202)


class CancelView(MeetingsView):
    def post(self, request, pk):
        services.cancel(self.find(pk), request._request)
        return self.answer(pk, 202)


class ItemListView(MeetingsView):
    def post(self, request, pk):
        services.add_item(self.find(pk), self.body(ItemSerializer))
        return self.answer(pk, 201)


class ItemView(MeetingsView):
    def patch(self, request, pk, item):
        meeting = self.find(pk)
        found = get_object_or_404(meeting.items, pk=item)
        services.change_item(meeting, found, self.body(ItemSerializer, found, partial=True))
        return self.answer(pk)

    def delete(self, request, pk, item):
        meeting = self.find(pk)
        services.remove_item(meeting, get_object_or_404(meeting.items, pk=item))
        return self.answer(pk)


class ApproveSerializer(serializers.Serializer):
    version = serializers.IntegerField()


class ApproveView(MeetingsView):
    def post(self, request, pk):
        seen = self.body(ApproveSerializer)["version"]
        services.approve(self.find(pk), seen, request._request)
        return self.answer(pk)


class ReopenView(MeetingsView):
    def post(self, request, pk):
        services.reopen(self.find(pk), request._request)
        return self.answer(pk)


class ChosenSerializer(serializers.Serializer):
    items = serializers.ListField(child=serializers.UUIDField(), max_length=services.MAX_ITEMS)


class TasksView(MeetingsView):
    def post(self, request, pk):
        chosen = self.body(ChosenSerializer)["items"]
        services.create_tasks(self.find(pk), chosen, request._request)
        return self.answer(pk)


class DecisionsView(MeetingsView):
    def post(self, request, pk):
        chosen = self.body(ChosenSerializer)["items"]
        services.save_decisions(self.find(pk), chosen, request._request)
        return self.answer(pk)


class FileView(MeetingsView):
    def post(self, request, pk):
        services.save_file(self.find(pk), request._request)
        return self.answer(pk)


class NotionSerializer(serializers.Serializer):
    destination = serializers.CharField(max_length=60)


class NotionView(MeetingsView):
    def post(self, request, pk):
        destination = self.body(NotionSerializer)["destination"]
        services.propose_page(self.find(pk), destination, request._request)
        return self.answer(pk, 202)


class MarkdownView(MeetingsView):
    def get(self, request, pk):
        meeting = self.find(pk, lock=False)
        response = HttpResponse(
            export.markdown(meeting), content_type="text/markdown; charset=utf-8"
        )
        response["Content-Disposition"] = f'attachment; filename="ata-{meeting.pk}.md"'
        response["Cache-Control"] = "no-store"
        return response
