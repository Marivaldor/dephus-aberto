"""Leva ao celular o sinal de que há avisos. As chamadas acontecem fora de transação.

O módulo só repete o que o painel já entregou: silêncio, limite e agrupamento são decididos em
`notifications`. Um envio pode se repetir depois de uma queda, e então ocupa o lugar do anterior."""

import json
import logging
from datetime import timedelta

from allauth.usersessions.models import UserSession
from django.core.cache import cache
from django.utils import timezone

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.crypto import decrypt
from apps.core.db import data_scope
from apps.notifications.models import Notification
from apps.policy import gate
from apps.push.client import Failure, Gone, Sender
from apps.push.models import Connection, Device, Sent, State
from apps.push.services import touched

logger = logging.getLogger(__name__)

RECENT = timedelta(hours=1)
KEEP = timedelta(days=30)
LOCK = 120


def _waiting(connection: Connection) -> list[Notification]:
    if gate.is_stopped(connection.owner_id):
        return []
    # Contexto que exige autorização fica de fora mesmo com ela, que pode valer só para a IA.
    contexts = Context.objects.filter(owner_id=connection.owner_id, requires_authorization=False)
    found = Notification.objects.filter(
        owner_id=connection.owner_id,
        context__in=contexts,
        delivered_at__gte=max(connection.since, timezone.now() - RECENT),
        read_at=None,
    )
    return list(found.exclude(pk__in=Sent.objects.values("notification"))[:200])


def _devices(owner_id) -> list[Device]:
    """Sessão encerrada pela web, vencida ou de senha trocada não recebe mais nada."""
    sessions = UserSession.objects.filter(user_id=owner_id)
    alive = {session.pk for session in sessions if session.exists()}
    rows = Device.objects.filter(owner_id=owner_id)
    rows.exclude(session__in=alive).delete()
    return list(rows)


def run(owner_id) -> None:
    lock = f"celular:rodada:{owner_id}"
    if not cache.add(lock, 1, LOCK):
        return
    try:
        _run(owner_id)
    finally:
        cache.delete(lock)


def _run(owner_id) -> None:
    now = timezone.now()
    with data_scope(owner_id):
        connection = Connection.objects.filter(owner_id=owner_id, state=State.READY).first()
        if connection is None or (connection.retry_at and connection.retry_at > now):
            return
        Sent.objects.filter(owner_id=owner_id, created_at__lt=now - KEEP).delete()
        notices, devices = _waiting(connection), _devices(owner_id)
    if not devices or not (notices or connection.test_requested):
        return
    sender = Sender(json.loads(decrypt(connection.key)), connection.project)
    reached, gone, failure = 0, [], None
    for device in devices:
        try:
            sender.send(device.fid, len(notices) or 1)
            reached += 1
        except Gone:
            gone.append(device.pk)
        except Failure as exc:
            failure = exc
            if exc.kind != "recusado":  # os outros aparelhos teriam a mesma resposta
                break
    with data_scope(owner_id):
        Device.objects.filter(pk__in=gone).delete()
        rows = Connection.objects.select_for_update(of=["self"])
        current = rows.filter(pk=connection.pk, key=connection.key).first()
        if current is None:  # o dono trocou ou desligou no meio
            return
        if reached:
            existing = Notification.objects.filter(pk__in=[n.pk for n in notices])
            Sent.objects.bulk_create(
                [
                    Sent(owner_id=owner_id, context_id=n.context_id, notification=n)
                    for n in existing
                ],
                ignore_conflicts=True,
            )
            touched(current)
        if reached or failure is None:
            current.test_requested = False
        if failure:
            _failed(current, failure, retry=not reached)
        current.save()


def _failed(connection: Connection, failure: Failure, *, retry: bool) -> None:
    connection.error = str(failure)
    if failure.kind == "chave":
        connection.state = State.BLOCKED
        record("celular.chave_recusada", user_id=connection.owner_id)
    elif retry:
        connection.failures = min(connection.failures + 1, 100)
        wait = failure.wait or min(60 * 2 ** (connection.failures - 1), 3600)
        connection.retry_at = timezone.now() + timedelta(seconds=wait)
    logger.warning("Notificação no celular: %s", failure)
