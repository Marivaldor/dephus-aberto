import logging

from celery import shared_task
from django.utils import timezone

from apps.ai.errors import AIError
from apps.ai.gateway import estimate_tokens, stream_reply
from apps.audit.services import record
from apps.chat import services, stream, tools
from apps.chat.models import Message, Role, Status
from apps.core.db import data_scope
from apps.memory.suggestions import suggest
from apps.policy.gate import is_stopped

logger = logging.getLogger(__name__)


@shared_task
def generate_reply(owner_id: str, message_id: str) -> None:
    with data_scope(owner_id):
        started = Message.objects.filter(pk=message_id, status=Status.QUEUED).update(
            status=Status.RUNNING
        )
        if not started:
            return  # já atendida, excluída ou dada como perdida
        context_id = Message.objects.values_list("context_id", flat=True).get(pk=message_id)
    stream.beat(message_id)

    partial: list[str] = []

    def on_text(text):
        partial.append(text)
        stream.publish(message_id, "delta", text)

    def on_reset():
        partial.clear()
        stream.publish(message_id, "reset")

    # Daqui em diante, o banco só mostra o contexto da conversa.
    with data_scope(owner_id, context_id):
        reply = Message.objects.select_related("context").get(pk=message_id)
        prompt = services.build_prompt(reply, tools.guidance(reply))
        toolbox = tools.toolbox(reply)
    try:
        result = stream_reply(
            owner_id=owner_id,
            context_id=context_id,
            agent="assistente",
            task="chat",
            messages=prompt,
            prompt_size=sum(estimate_tokens(str(p.content)) for m in prompt for p in m.parts),
            on_text=on_text,
            on_reset=on_reset,
            keep_going=lambda: stream.beat(message_id),
            reference=message_id,
            conversation=reply.conversation_id,
            toolbox=toolbox,
        )
        changes = {
            "status": Status.STOPPED if result.stopped else Status.DONE,
            "content": result.text,
            "model": result.model,
        }
    except AIError as exc:
        changes = {"status": Status.FAILED, "content": "".join(partial), "error": exc.message}
        with data_scope(owner_id):
            record(
                "chat.falha",
                user_id=owner_id,
                context_id=context_id,
                target=message_id,
                details={"codigo": exc.code},
            )
    except Exception:
        logger.exception("Falha inesperada ao gerar a resposta")
        changes = {
            "status": Status.FAILED,
            "content": "".join(partial),
            "error": "Erro interno ao gerar a resposta. O detalhe está no registro do servidor.",
        }
    with data_scope(owner_id, context_id):
        Message.objects.filter(pk=message_id).update(**changes, finished_at=timezone.now())
    stream.publish(message_id, "done")
    if changes["status"] == Status.DONE and reply.context.suggest_memories:
        suggest_memories.delay(owner_id, message_id)


def _active(owner_id) -> bool:
    with data_scope(owner_id):
        return not is_stopped(owner_id)


@shared_task
def suggest_memories(owner_id: str, reply_id: str) -> None:
    """Roda depois da resposta. Uma falha aqui não afeta a conversa."""
    with data_scope(owner_id):
        reply = Message.objects.filter(pk=reply_id).first()
        question = (
            not is_stopped(owner_id)
            and reply
            and (
                Message.objects.filter(
                    conversation_id=reply.conversation_id,
                    role=Role.USER,
                    created_at__lte=reply.created_at,
                )
                .order_by("-created_at")
                .first()
            )
        )
    if not question:
        return
    try:
        suggest(
            owner_id,
            reply.context_id,
            reply.conversation_id,
            question.content,
            still_allowed=lambda: _active(owner_id),
        )
    except AIError as exc:
        logger.warning("Sugestão de memória não gerada: %s", exc.code)
