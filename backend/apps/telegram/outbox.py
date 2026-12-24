"""Envios. O estado "enviando" é gravado antes da chamada: se o processo cair no meio, o envio
fica como não confirmado e não se repete. Uma edição pode ser repetida sem efeito colateral."""

import time
import uuid
from datetime import timedelta

from django.utils import timezone

from apps.chat.models import ACTIVE as CHAT_ACTIVE
from apps.chat.models import ToolCall
from apps.chat.services import fail_if_lost
from apps.core.db import data_scope
from apps.notifications.models import Kind, Notification
from apps.policy import gate
from apps.policy.models import ActionRequest
from apps.policy.models import Status as ActionStatus
from apps.telegram import render
from apps.telegram.client import Bot, Failure
from apps.telegram.models import Connection, Delivery, Purpose, State, Status
from apps.telegram.services import Rules, lock

RECENT = timedelta(hours=24)
STALE = timedelta(minutes=2)
MAX_ATTEMPTS = 5
PER_CYCLE = 10
NEEDS = {  # basta uma das permissões do contexto
    Purpose.NOTICE: ["notices"],
    Purpose.ACTION: ["notices", "chat"],
    Purpose.REPLY: ["chat"],
}
PACE = 1.0  # o Telegram pede cerca de uma mensagem por segundo em cada conversa


def add_action(connection: Connection, action: ActionRequest, notification=None) -> Delivery:
    return Delivery.objects.create(
        owner_id=connection.owner_id,
        context_id=action.context_id,
        purpose=Purpose.ACTION,
        group=uuid.uuid4(),
        chat_id=connection.chat_id,
        notification=notification,
        action=action,
    )


def collect(connection: Connection) -> None:
    """Leva ao Telegram o que o painel já entregou. Silêncio, limite e agrupamento foram
    decididos lá. O que já foi lido no painel não precisa interromper de novo."""
    owner_id = connection.owner_id
    if gate.is_stopped(owner_id):
        return
    contexts = [c.pk for c in Rules(owner_id).allowed("notices")]
    since = max(connection.linked_at, timezone.now() - RECENT)
    sent = Delivery.objects.exclude(notification=None).values("notification")
    found = Notification.objects.filter(
        owner_id=owner_id, context__in=contexts, delivered_at__gte=since, read_at=None
    ).exclude(pk__in=sent)
    group = uuid.uuid4()
    for notice in found.order_by("delivered_at")[:50]:
        if notice.kind == Kind.APPROVAL:
            action = ActionRequest.objects.filter(
                context=notice.context_id, reference=notice.reference, status=ActionStatus.PENDING
            ).first()
            if action:
                add_action(connection, action, notice)
            continue
        Delivery.objects.create(
            owner_id=owner_id,
            context_id=notice.context_id,
            purpose=Purpose.NOTICE,
            group=group,
            chat_id=connection.chat_id,
            notification=notice,
        )


def _load(**filters) -> list[Delivery]:
    related = "context", "notification", "action", "reply"
    return list(Delivery.objects.select_related(*related).filter(**filters))


def _claim(owner_id, mark) -> tuple[list, dict] | None:
    now = timezone.now()
    with data_scope(owner_id):
        connection = lock(owner_id, mark)
        if connection.state != State.LINKED:
            return None
        rows = Delivery.objects.filter(owner_id=owner_id, status=Status.QUEUED)
        if gate.is_stopped(owner_id):  # só responde ao que o dono pediu
            rows = rows.filter(purpose=Purpose.REPLY)
        first = rows.exclude(retry_at__gt=now).order_by("created_at").first()
        if first is None:
            return None
        items, rules = _load(group=first.group, status=Status.QUEUED), Rules(owner_id)
        needs = NEEDS[first.purpose]
        if not any(rules.allows(item.context_id, what) for item in items for what in needs):
            _close(items, Status.CANCELLED, "O contexto deixou de enviar ao Telegram.")
            return [], {}
        body = render.cover(items, rules)
        Delivery.objects.filter(pk__in=[i.pk for i in items]).update(
            status=Status.SENDING, attempts=first.attempts + 1, changed_at=now
        )
        first.attempts += 1
        return items, {"chat_id": first.chat_id, "protect_content": True, **body}


def _close(items, status: Status, error="", **changes) -> None:
    now = timezone.now()
    Delivery.objects.filter(pk__in=[item.pk for item in items]).update(
        status=status, error=error, changed_at=now, finished_at=now, **changes
    )


def _send(owner_id, items, params, bot: Bot) -> bool:
    """Devolve se vale tentar os próximos agora."""
    failure, sent = None, None
    try:
        sent = bot("sendMessage", **params)
    except Failure as exc:
        failure = exc
    with data_scope(owner_id):
        if failure is None:
            follow = items[0].purpose == Purpose.REPLY
            _close(items, Status.SENT, message_id=sent["message_id"], follow=follow)
        elif _can_repeat(failure, items[0]):
            wait = failure.wait or 5 * 2 ** items[0].attempts
            Delivery.objects.filter(pk__in=[item.pk for item in items]).update(
                status=Status.QUEUED, error=str(failure)
            )
            Delivery.objects.filter(owner_id=owner_id, status=Status.QUEUED).update(
                retry_at=timezone.now() + timedelta(seconds=wait)
            )
        else:
            uncertain = failure.kind == "incerto"
            _close(items, Status.UNCERTAIN if uncertain else Status.FAILED, str(failure))
    if failure and failure.kind == "chave":
        raise failure
    return failure is None


def _can_repeat(failure: Failure, item: Delivery) -> bool:
    if item.attempts >= MAX_ATTEMPTS:
        return False
    if failure.kind == "incerto":
        return item.purpose == Purpose.REPLY
    return failure.kind in ("fora", "ritmo")


def _settle(owner_id, item: Delivery) -> dict | None:
    """O desfecho a mostrar na mensagem que já foi enviada, ou None se ainda não houver."""
    if item.purpose == Purpose.ACTION:
        waiting = item.action.status in (ActionStatus.PENDING, ActionStatus.APPROVED)
        return None if waiting else render.content(render.cut(render.outcome(item.action), "/"))
    if fail_if_lost(item.reply).status in CHAT_ACTIVE:
        return None
    return render.reply(item, Rules(owner_id))


def _follow(owner_id, mark, bot: Bot) -> bool:
    now = timezone.now()
    with data_scope(owner_id):
        lock(owner_id, mark)
        waiting = _load(owner_id=owner_id, follow=True, status=Status.SENT)
        ready = [(item, _settle(owner_id, item)) for item in waiting]
    for item, body in ready:
        if body is None or (item.retry_at and item.retry_at > now):
            continue
        try:
            bot("editMessageText", chat_id=item.chat_id, message_id=item.message_id, **body)
        except Failure as exc:
            if exc.kind == "chave":
                raise
            tries = item.attempts + 1
            again = exc.kind in ("fora", "ritmo", "incerto") and tries < MAX_ATTEMPTS
            with data_scope(owner_id):
                Delivery.objects.filter(pk=item.pk).update(
                    attempts=tries,
                    follow=again,
                    error="" if again else "A resposta ficou só no painel.",
                    retry_at=now + timedelta(seconds=exc.wait or 2**tries),
                )
            continue
        with data_scope(owner_id):
            connection = lock(owner_id, mark)
            if not Delivery.objects.filter(pk=item.pk, follow=True).update(
                follow=False, finished_at=timezone.now()
            ):
                continue
            if item.purpose == Purpose.REPLY:  # propostas que a conversa preparou
                calls = ToolCall.objects.filter(
                    message=item.reply_id, action__status=ActionStatus.PENDING
                )
                for call in calls.select_related("action"):
                    add_action(connection, call.action)
    return bool(waiting)


def run(owner_id, mark, bot: Bot) -> bool:
    """Envia o que há para enviar. Devolve se há uma conversa em andamento."""
    with data_scope(owner_id):
        connection = lock(owner_id, mark)
        if connection.state != State.LINKED:
            return False
        lost = Delivery.objects.filter(
            owner_id=owner_id,
            status=Status.SENDING,
            changed_at__lt=timezone.now() - STALE,
        )
        # "Pensando..." não tem conteúdo nem efeito: repetir é melhor que ficar sem resposta.
        lost.filter(purpose=Purpose.REPLY).update(status=Status.QUEUED)
        lost.update(
            status=Status.UNCERTAIN,
            error="O envio foi interrompido antes da confirmação.",
            finished_at=timezone.now(),
        )
        collect(connection)
    for turn in range(PER_CYCLE):
        claimed = _claim(owner_id, mark)
        if claimed is None:
            break
        if claimed[0]:
            if turn:
                time.sleep(PACE)
            if not _send(owner_id, *claimed, bot):
                break
    return _follow(owner_id, mark, bot)
