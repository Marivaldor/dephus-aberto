"""Leitura da transcrição pela IA, um lote por vez, sempre no worker. Cada lote é gravado antes do
seguinte, então uma queda repete no máximo a chamada que estava em curso."""

import logging
import uuid
from datetime import timedelta

from django.core.cache import cache
from django.db import InterfaceError, OperationalError, transaction
from django.utils import timezone
from pydantic_ai.messages import ModelRequest, SystemPromptPart, UserPromptPart

from apps.ai import catalog, costs
from apps.ai.errors import AIError
from apps.ai.gateway import estimate_tokens, stream_reply
from apps.core.db import data_scope
from apps.meetings import prompts
from apps.meetings.models import ACTIVE, Item, Meeting, Status
from apps.policy.gate import is_stopped, stop_signal

logger = logging.getLogger(__name__)

AGENT = "reuniao"
LEASE = timedelta(seconds=120)  # sem sinal por mais tempo que isso, o processo caiu


class _Interrupted(Exception):
    """O dono pediu para parar, ou a parada geral foi ativada."""


def _key(kind: str, pk) -> str:
    return f"reuniao:{kind}:{pk}"


def destination(context) -> dict:
    """Para quem as falas vão, e se o contexto permite. O gateway confere de novo ao chamar."""
    model = catalog.models().get(costs.get_settings(context.owner_id).primary_model)
    if model is None:
        return {"name": "", "allowed": False}
    provider = catalog.providers()[model.provider]
    return {
        "name": f"{provider.name}, modelo {model.label}",
        "allowed": not provider.external or context.external_ai_allowed,
    }


def dispatch(meeting: Meeting) -> None:
    from apps.meetings.tasks import read_transcript

    ids = str(meeting.owner_id), str(meeting.context_id), str(meeting.pk)
    transaction.on_commit(lambda: read_transcript.delay(*ids))


def ask_to_stop(meeting: Meeting) -> None:
    meeting.status = Status.CANCELLING
    meeting.save(update_fields=["status"])
    transaction.on_commit(lambda: cache.set(_key("parar", meeting.pk), "1", 3600))
    if not _alive(meeting):
        dispatch(meeting)


def _alive(meeting: Meeting) -> bool:
    return bool(meeting.lease) and cache.get(_key("viva", meeting.pk)) == str(meeting.lease)


def _finish(meeting: Meeting, reason: str = "") -> None:
    """O que já foi lido vira uma ata para revisar, com o que faltou declarado."""
    some = meeting.read_lines or meeting.items.exists()
    meeting.status = Status.REVIEW if some else Status.OPEN
    meeting.reason, meeting.lease, meeting.finished_at = reason[:300], None, timezone.now()


def _requested(meeting: Meeting) -> bool:
    if meeting.status == Status.CANCELLING:
        _finish(meeting, "Interrompida por você.")
    elif is_stopped(meeting.owner_id):
        _finish(meeting, "Interrompida pela parada geral.")
    else:
        return False
    return True


def _claim(ids, pk, token) -> tuple[Meeting, prompts.Batch] | None:
    with data_scope(*ids):
        found = Meeting.objects.select_for_update(of=["self"]).filter(pk=pk, status__in=ACTIVE)
        meeting = found.first()
        if meeting is None or _alive(meeting):
            return None
        if _requested(meeting):
            meeting.save()
            return None
        meeting.lease, meeting.worked_at = token, timezone.now()
        meeting.save()
        cache.delete(_key("parar", pk))
        cache.set(_key("viva", pk), str(token), LEASE.total_seconds())
        return meeting, prompts.batch(meeting.transcript.lines, meeting.read_lines)


def _ask(ids, meeting: Meeting, part: prompts.Batch, token) -> str:
    def keep_going() -> bool:
        """Consulta só o cache: é chamada de dentro da leitura da resposta da IA."""
        cache.set(_key("viva", meeting.pk), str(token), LEASE.total_seconds())
        return not (cache.get(_key("parar", meeting.pk)) or stop_signal(ids[0]))

    system, prompt = prompts.request(meeting, part)
    reply = stream_reply(
        owner_id=ids[0],
        context_id=ids[1],
        agent=AGENT,
        task="ata",
        messages=[ModelRequest(parts=[SystemPromptPart(system), UserPromptPart(prompt)])],
        prompt_size=estimate_tokens(system + prompt),
        on_text=lambda text: None,
        on_reset=lambda: None,
        keep_going=keep_going,
        reference=meeting.pk,
        job_limit=meeting.budget_usd,
    )
    if reply.stopped:
        raise _Interrupted
    return reply.text


def _store(meeting: Meeting, part: prompts.Batch, found, topics) -> None:
    known = {(i.kind, prompts.letters(i.text)) for i in meeting.items.all()}
    for item in found:
        mark = item["kind"], prompts.letters(item["text"])
        if mark in known:
            continue
        known.add(mark)
        Item.objects.create(
            owner_id=meeting.owner_id, context_id=meeting.context_id, meeting=meeting, **item
        )
    meeting.topics = list(dict.fromkeys([*meeting.topics, *topics]))[: prompts.MAX_TOPICS]
    meeting.read_lines = part.last
    meeting.version += 1
    if meeting.read_lines >= meeting.total_lines:
        _finish(meeting)


def advance(owner_id, context_id, pk) -> None:
    """Lê um lote e agenda o próximo."""
    ids, token = (owner_id, context_id), uuid.uuid4()
    claimed = _claim(ids, pk, token)
    if claimed is None:
        return
    meeting, part = claimed
    found, topics, reason = None, [], ""
    try:
        answer = _ask(ids, meeting, part, token)
        found, topics, refused = prompts.read(
            answer, part, timezone.localtime(meeting.starts_at).date()
        )
        if refused:
            logger.info("Ata: %s item(ns) sem trecho de origem foram recusados", refused)
    except _Interrupted:
        pass  # `_requested` confirma logo abaixo
    except prompts.BadAnswer:
        reason = "A IA não respondeu no formato esperado."
    except AIError as exc:
        reason = exc.message
    except (InterfaceError, OperationalError):
        # O banco caiu no meio. A reunião segue como "lendo", e a varredura retoma o lote.
        logger.warning("Banco indisponível na ata %s", pk)
        return
    except Exception:
        logger.exception("Falha inesperada na ata %s", pk)
        reason = "Erro interno. O detalhe está no registro do servidor."
    with data_scope(*ids):
        meeting = Meeting.objects.select_for_update().filter(pk=pk, lease=token).first()
        if meeting is None:  # outro processo assumiu
            return
        if found is not None:  # o que já foi pago não se perde
            _store(meeting, part, found, topics)
        elif reason:
            _finish(meeting, reason)
        meeting.lease = None
        if meeting.status in ACTIVE and not _requested(meeting):
            dispatch(meeting)
        meeting.save()


def sweep() -> None:
    """Reenvia leituras cujo processo caiu ou cuja mensagem se perdeu na fila."""
    limit = timezone.now() - LEASE
    for meeting in Meeting.objects.filter(status__in=ACTIVE):
        if max(filter(None, [meeting.worked_at, meeting.started_at])) < limit:
            if not _alive(meeting):
                dispatch(meeting)
