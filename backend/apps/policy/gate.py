"""Portão único das ações autônomas. O modelo de IA não participa destas decisões."""

import hashlib
import json
import logging
from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import data_scope
from apps.policy import tools
from apps.policy.models import ActionRequest, PolicyState, Status, ToolAuthorization

logger = logging.getLogger(__name__)

VALID_FOR = timedelta(hours=48)
OPEN = [Status.PENDING, Status.APPROVED]


class Refused(Exception):
    """Decisão que não pode ser aceita. O texto é mostrado ao dono."""


class _Stopped(Exception):
    pass


def is_stopped(owner_id) -> bool:
    return PolicyState.objects.filter(owner_id=owner_id, stopped_at__isnull=False).exists()


def _signal(owner_id) -> str:
    return f"parada-geral:{owner_id}"


def stop_signal(owner_id) -> bool:
    """Aviso rápido da parada, para interromper uma chamada em curso, onde não dá para consultar o
    banco. Quem decide continua sendo `is_stopped`."""
    return cache.get(_signal(owner_id)) is not None


def fingerprint(tool: str, arguments: dict, preview: list) -> str:
    content = json.dumps([tool, arguments, preview], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(content.encode()).hexdigest()


def runs_alone(context: Context, tool_key: str) -> bool:
    """Só no nível Executor ou acima, com autorização permanente, e nunca com efeito destrutivo
    ou externo."""
    return (
        context.autonomy_level >= AutonomyLevel.EXECUTOR
        and not tools.get(tool_key).always_asks
        and ToolAuthorization.objects.filter(context=context, tool=tool_key).exists()
    )


def _log(action, request: ActionRequest, http=None):
    """O texto mostrado ao dono pode ter dados pessoais: a auditoria guarda só o identificador."""
    record(
        action,
        request=http,
        user_id=request.owner_id,
        context_id=request.context_id,
        target=str(request.pk),
        details={"ferramenta": request.tool, "automatica": request.automatic},
    )


def _close(request: ActionRequest, status: Status, result=""):
    request.status, request.result = status, result[:500]
    request.finished_at = timezone.now()
    if tools.get(request.tool).destructive:
        request.preview = []  # não conservar o título do que foi, ou seria, excluído
    request.save()


def _dispatch(request: ActionRequest):
    from apps.policy.tasks import execute_action

    ids = str(request.owner_id), str(request.context_id), str(request.pk)
    transaction.on_commit(lambda: execute_action.delay(*ids))


@transaction.atomic
def propose(
    context, tool_key, arguments, *, summary, preview, source, reference=None, always_ask=False
):
    """Prepara uma ação. Devolve None se a política não permitir nem preparar.

    `always_ask` ignora a autorização permanente: use quando um modelo escolheu os argumentos."""
    if is_stopped(context.owner_id) or context.autonomy_level < AutonomyLevel.COPILOT:
        return None
    mark = fingerprint(tool_key, arguments, preview)
    current = ActionRequest.objects.filter(context=context, status__in=OPEN)
    if same := current.filter(fingerprint=mark).first():
        return same
    if reference:  # argumentos novos para a mesma situação substituem o pedido anterior
        for old in current.select_for_update().filter(
            reference=reference, tool=tool_key, status=Status.PENDING
        ):
            _close(old, Status.CANCELLED, "Substituída por um pedido mais recente.")
            _log("acao.cancelada", old)
    automatic = not always_ask and runs_alone(context, tool_key)
    now = timezone.now()
    request = ActionRequest.objects.create(
        owner_id=context.owner_id,
        context=context,
        tool=tool_key,
        summary=summary,
        arguments=arguments,
        preview=preview,
        fingerprint=mark,
        status=Status.APPROVED if automatic else Status.PENDING,
        automatic=automatic,
        source=source,
        reference=reference,
        expires_at=now + VALID_FOR,
        decided_at=now if automatic else None,
    )
    _log("acao.preparada", request)
    if automatic:
        _dispatch(request)
    return request


def approve(request: ActionRequest, seen: str, http=None) -> ActionRequest:
    """`request` deve vir travado. `seen` é a impressão digital do que estava na tela."""
    if request.status != Status.PENDING:
        raise Refused("Este pedido já foi resolvido.")
    if request.expires_at <= timezone.now():
        raise Refused("Este pedido expirou.")
    if is_stopped(request.owner_id):
        raise Refused("A parada geral está ativa. Retome as atividades antes de aprovar.")
    if seen != request.fingerprint:
        raise Refused("O pedido mudou desde que você abriu a tela. Confira de novo.")
    request.status, request.decided_at = Status.APPROVED, timezone.now()
    request.save()
    _log("acao.aprovada", request, http)
    _dispatch(request)
    return request


def reject(request: ActionRequest, http=None) -> ActionRequest:
    if request.status != Status.PENDING:
        raise Refused("Este pedido já foi resolvido.")
    request.decided_at = timezone.now()
    _close(request, Status.REJECTED)
    _log("acao.recusada", request, http)
    return request


def withdraw(reference) -> None:
    """A situação que motivou o pedido acabou: não há mais o que decidir."""
    for request in ActionRequest.objects.select_for_update(skip_locked=True).filter(
        reference=reference, status=Status.PENDING
    ):
        _close(request, Status.CANCELLED, "A situação se resolveu antes da sua decisão.")
        _log("acao.cancelada", request)


def _blocked(request: ActionRequest) -> str:
    if is_stopped(request.owner_id):
        return "Parada geral ativada antes da execução."
    if request.expires_at <= timezone.now():
        return "O prazo acabou antes da execução."
    if request.context.autonomy_level < AutonomyLevel.COPILOT:
        return "O nível de autonomia do contexto não permite mais esta ação."
    if request.automatic and not runs_alone(request.context, request.tool):
        return "A autorização permanente foi retirada antes da execução."
    if request.fingerprint != fingerprint(request.tool, request.arguments, request.preview):
        return "Os argumentos não são os que foram aprovados."
    return ""


def execute(owner_id, context_id, request_id) -> None:
    """Executa no máximo uma vez. Se o processo cair no meio, o banco desfaz tudo e a ação
    continua aprovada: a varredura a reenvia. Dois processos nunca pegam o mesmo pedido."""
    with data_scope(owner_id, context_id):
        request = (
            ActionRequest.objects.select_for_update(skip_locked=True, of=["self"])
            .select_related("context")
            .filter(pk=request_id, status=Status.APPROVED)
            .first()
        )
        if request is None:
            return
        if reason := _blocked(request):
            _close(request, Status.CANCELLED, reason)
            _log("acao.cancelada", request)
            return
        try:
            with transaction.atomic():
                result = tools.get(request.tool).run(request.context, request.arguments)
                if is_stopped(owner_id):  # parada acionada durante a execução: desfaz
                    raise _Stopped
        except _Stopped:
            _close(request, Status.CANCELLED, "Desfeita pela parada geral.")
            _log("acao.cancelada", request)
        except Exception:
            logger.exception("Falha ao executar a ação %s", request.pk)
            _close(request, Status.FAILED, "Erro interno. Nada foi alterado.")
            _log("acao.falhou", request)
        else:
            _close(request, Status.DONE, result)
            _log("acao.executada", request)


def stop(owner_id, http=None) -> None:
    PolicyState.objects.update_or_create(owner_id=owner_id, defaults={"stopped_at": timezone.now()})
    record("parada_geral.ativada", request=http, user_id=owner_id)
    transaction.on_commit(lambda: cache.set(_signal(owner_id), "1", 3600))


def cancel_queue(owner_id) -> None:
    """Depois da parada: tira da fila o que foi aprovado. O que está em execução desiste sozinho."""
    queued = ActionRequest.objects.select_for_update(skip_locked=True).filter(
        status=Status.APPROVED
    )
    for request in queued:
        _close(request, Status.CANCELLED, "Cancelada pela parada geral.")
        _log("acao.cancelada", request)


def resume(owner_id, http=None) -> None:
    if PolicyState.objects.filter(owner_id=owner_id).update(stopped_at=None):
        record("parada_geral.encerrada", request=http, user_id=owner_id)
        transaction.on_commit(lambda: cache.delete(_signal(owner_id)))


def sweep() -> None:
    """Vence pedidos sem resposta e reenvia os aprovados que ninguém executou."""
    now = timezone.now()
    late = ActionRequest.objects.select_for_update(skip_locked=True).filter(
        status=Status.PENDING, expires_at__lte=now
    )
    for request in late:
        _close(request, Status.EXPIRED)
        _log("acao.expirada", request)
    for request in ActionRequest.objects.filter(
        status=Status.APPROVED, decided_at__lte=now - timedelta(seconds=30)
    ):
        _dispatch(request)
