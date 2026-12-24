"""O que chega do Telegram. Cada mensagem é tratada uma vez: a posição de leitura avança na mesma
transação do efeito. As chamadas ao Telegram saem só depois de confirmada."""

import logging
import uuid
from collections.abc import Callable

from django.db import InterfaceError, OperationalError
from django.utils import timezone

from apps.audit.services import record
from apps.briefing import services as briefing
from apps.briefing.models import Briefing
from apps.chat import services as chat
from apps.chat.models import ACTIVE as CHAT_ACTIVE
from apps.chat.models import Conversation
from apps.core.db import data_scope
from apps.notifications.models import Notification
from apps.policy import gate, tools
from apps.policy.models import ActionRequest
from apps.policy.models import Status as ActionStatus
from apps.telegram import render
from apps.telegram.client import Bot, Failure
from apps.telegram.models import Connection, Delivery, Purpose, State, Status
from apps.telegram.outbox import add_action
from apps.telegram.services import Gone, Rules, link, lock

logger = logging.getLogger(__name__)
Step = Callable[[Bot], object]
MAX_PENDING = 5


def handle(owner_id, mark, update: dict, bot: Bot) -> None:
    number = update["update_id"]
    try:
        with data_scope(owner_id):
            connection = lock(owner_id, mark)
            if number < connection.offset:
                return
            Connection.objects.filter(pk=connection.pk).update(offset=number + 1)
            connection.offset = number + 1
            steps = _route(connection, update)
    except (Gone, OperationalError, InterfaceError):
        raise  # conexão desfeita ou banco fora do ar: a mensagem continua na fila
    except Exception:
        # Formato inesperado ou defeito: pula esta mensagem em vez de travar as próximas.
        logger.exception("Mensagem do Telegram não tratada")
        with data_scope(owner_id):
            lock(owner_id, mark)
            Connection.objects.filter(owner_id=owner_id).update(offset=number + 1)
        return
    for step in steps:
        try:
            step(bot)
        except Failure as exc:
            if exc.kind == "chave":
                raise
            logger.warning("Resposta ao Telegram não confirmada: %s", exc)


def _route(connection: Connection, update: dict) -> list[Step]:
    if query := update.get("callback_query"):
        return _callback(connection, query)
    if message := update.get("message"):
        return _message(connection, message)
    return []


def _refuse(connection: Connection) -> list[Step]:
    """Conta desconhecida, grupo ou robô: não responde e não guarda o que foi escrito."""
    Connection.objects.filter(pk=connection.pk).update(
        refused_count=connection.refused_count + 1, refused_at=timezone.now()
    )
    return []


def _say(chat_id: int, text: str, rows=()) -> Step:
    body = render.content(text, rows)
    return lambda bot: bot("sendMessage", chat_id=chat_id, protect_content=True, **body)


def _message(connection: Connection, message: dict) -> list[Step]:
    person, place = message.get("from") or {}, message["chat"]
    private = place["type"] == "private" and person.get("id") == place["id"]
    if not private or person.get("is_bot"):
        return _refuse(connection)
    text = message.get("text") or ""
    chat_id = place["id"]
    command, _, argument = text.partition(" ")
    if command == "/start" and argument:
        names = [person.get("first_name"), person.get("last_name")]
        name = " ".join(filter(None, names))
        if person.get("username"):
            name += f" (@{person['username']})"
        if link(connection, argument.strip(), chat_id, name):
            return [_say(chat_id, f"Conta vinculada ao seu Dephus.\n\n{render.HELP}")]
        if connection.state == State.LINKED and connection.chat_id == chat_id:
            return [_say(chat_id, "Este código não vale mais. Sua conta continua vinculada.")]
        return _refuse(connection)
    if connection.state != State.LINKED or connection.chat_id != chat_id:
        return _refuse(connection)
    if not text:
        return [_say(chat_id, "Por enquanto só leio mensagens de texto.")]
    if text.startswith("/"):
        name = command.partition("@")[0]
        return COMMANDS.get(name, _help)(connection)
    return _ask(connection, text)


def _help(connection: Connection) -> list[Step]:
    return [_say(connection.chat_id, render.HELP)]


def _stop(connection: Connection) -> list[Step]:
    owner_id = connection.owner_id
    gate.stop(owner_id)
    record("telegram.parada_geral", user_id=owner_id)

    def cancel(bot):  # transação separada: a parada vale antes de mexer na fila
        with data_scope(owner_id):
            gate.cancel_queue(owner_id)

    text = "Parada geral ativada. Para retomar, abra o painel e confirme o segundo fator."
    return [cancel, _say(connection.chat_id, text)]


def _summary(connection: Connection) -> list[Step]:
    owner_id, rules = connection.owner_id, Rules(connection.owner_id)
    if not rules.allowed("content"):
        return [_say(connection.chat_id, "Nenhum contexto tem o texto liberado para o Telegram.")]
    if not Briefing.objects.filter(owner_id=owner_id, date=timezone.localdate()).exists():
        briefing.generate(owner_id)
    return [_say(connection.chat_id, render.cut(render.summary(owner_id, rules), "/inicio"))]


def _pending(connection: Connection) -> list[Step]:
    if gate.is_stopped(connection.owner_id):
        return [_say(connection.chat_id, "A parada geral está ativa. Retome no painel.")]
    contexts = Rules(connection.owner_id).allowed("notices")
    found = ActionRequest.objects.filter(
        context__in=contexts, status=ActionStatus.PENDING, expires_at__gt=timezone.now()
    )
    total = found.count()
    for action in found.order_by("expires_at")[:MAX_PENDING]:
        add_action(connection, action)
    if not total:
        return [_say(connection.chat_id, "Nenhuma ação aguarda sua decisão.")]
    if total > MAX_PENDING:
        text = f"Há {total} ações. Envio as {MAX_PENDING} que vencem primeiro."
        return [_say(connection.chat_id, text)]
    return []


def _choose(connection: Connection) -> list[Step]:
    allowed = Rules(connection.owner_id).allowed("chat")
    if not allowed:
        text = "Nenhum contexto tem a conversa pelo Telegram ligada. Ligue em Telegram, no painel."
        return [_say(connection.chat_id, text)]
    rows = [[render.button(c.name, f"c:{c.pk.hex}")] for c in allowed]
    return [_say(connection.chat_id, "Em qual contexto você quer conversar?", rows)]


def _new(connection: Connection) -> list[Step]:
    Connection.objects.filter(pk=connection.pk).update(conversation=None)
    return [_say(connection.chat_id, "Certo. A próxima mensagem começa outra conversa.")]


COMMANDS = {
    "/parar": _stop,
    "/resumo": _summary,
    "/pendentes": _pending,
    "/contexto": _choose,
    "/nova": _new,
}


def _ask(connection: Connection, text: str) -> list[Step]:
    allowed = Rules(connection.owner_id).allowed("chat")
    context = next((c for c in allowed if c.pk == connection.context_id), None)
    if context is None:
        if len(allowed) != 1:
            return _choose(connection)
        context = allowed[0]
    with data_scope(connection.owner_id, context.pk):  # daqui em diante, só este contexto
        # A de outro contexto não aparece aqui, e uma excluída também não.
        conversation = Conversation.objects.filter(pk=connection.conversation_id).first()
        if conversation is None:
            conversation, reply = chat.start(context, text)
        else:
            for last in conversation.messages.filter(status__in=CHAT_ACTIVE):
                if chat.fail_if_lost(last).status in CHAT_ACTIVE:
                    wait = "Ainda estou respondendo a anterior. Envie de novo em instantes."
                    return [_say(connection.chat_id, wait)]
            _, reply = chat.ask(conversation, text)
        Delivery.objects.create(
            owner_id=connection.owner_id,
            context=context,
            purpose=Purpose.REPLY,
            group=uuid.uuid4(),
            chat_id=connection.chat_id,
            reply=reply,
        )
    Connection.objects.filter(pk=connection.pk).update(context=context, conversation=conversation)
    return []


def _callback(connection: Connection, query: dict) -> list[Step]:
    place = query.get("message") or {}
    chat_id = (place.get("chat") or {}).get("id")
    if connection.state != State.LINKED or connection.chat_id != chat_id:
        return _refuse(connection)
    if query["from"]["id"] != connection.chat_id:
        return _refuse(connection)
    kind, _, value = (query.get("data") or "").partition(":")
    pk, message_id = uuid.UUID(value), place["message_id"]
    if kind == "c":
        notice, body = _context(connection, pk)
    elif kind == "v":
        notice, body = _reveal(connection, pk, message_id)
    elif kind in ("a", "r"):
        notice, body = _decide(connection, pk, message_id, approve=kind == "a")
    else:
        notice, body = "Botão desconhecido.", None
    steps: list[Step] = [
        lambda bot: bot(
            "answerCallbackQuery",
            callback_query_id=query["id"],
            text=notice[:200],
            show_alert=bool(notice),
        )
    ]
    if body:
        steps.append(
            lambda bot: bot("editMessageText", chat_id=chat_id, message_id=message_id, **body)
        )
    return steps


def _context(connection: Connection, pk) -> tuple[str, dict | None]:
    context = next((c for c in Rules(connection.owner_id).allowed("chat") if c.pk == pk), None)
    if context is None:
        return "Este contexto não está mais liberado para conversa.", None
    if connection.context_id != context.pk:
        Connection.objects.filter(pk=connection.pk).update(context=context, conversation=None)
    return "", render.content(f"Contexto da conversa: {context.name}. Pode escrever.")


def _reveal(connection: Connection, group, message_id) -> tuple[str, dict | None]:
    rules = Rules(connection.owner_id)
    items = list(
        Delivery.objects.select_related("context", "notification", "action").filter(
            owner_id=connection.owner_id, group=group, chat_id=connection.chat_id
        )
    )
    # Um envio não confirmado que o dono tocou chegou: o toque é a confirmação.
    if not items or items[0].message_id not in (None, message_id):
        return "Esta mensagem não vale mais.", None
    now = timezone.now()
    Delivery.objects.filter(pk__in=[item.pk for item in items]).update(
        message_id=message_id, status=Status.SENT, error="", changed_at=now
    )
    if not any(rules.allows(item.context_id, "content") for item in items):
        return "", render.content(render.HIDDEN)
    shown = [
        item.notification_id
        for item in items
        if item.notification_id and rules.allows(item.context_id, "content")
    ]
    Notification.objects.filter(pk__in=shown, read_at=None).update(read_at=now)
    if items[0].purpose == Purpose.NOTICE:
        return "", render.notices(items, rules)
    body, open_ = render.action(items[0], connection)
    mark = items[0].action.fingerprint if open_ else ""
    Delivery.objects.filter(pk=items[0].pk).update(fingerprint=mark, follow=open_)
    return "", body


def _decide(connection, pk, message_id, approve: bool) -> tuple[str, dict | None]:
    item = Delivery.objects.filter(
        pk=pk, owner_id=connection.owner_id, chat_id=connection.chat_id, message_id=message_id
    ).first()
    if item is None or not item.fingerprint:
        return "Este pedido não vale mais.", None
    if not Rules(connection.owner_id).allows(item.context_id, "content"):
        return "Este contexto não está mais liberado. Decida no painel.", None
    action = (
        ActionRequest.objects.select_for_update(of=["self"])
        .select_related("context")
        .get(pk=item.action_id)
    )
    if approve and (not connection.can_approve or tools.get(action.tool).always_asks):
        return "A aprovação deste pedido é feita no painel.", None
    try:
        if approve:
            gate.approve(action, item.fingerprint)
        else:
            gate.reject(action)
    except gate.Refused as exc:
        return str(exc), render.content(render.outcome(action))
    record(
        "telegram.acao_decidida",
        user_id=connection.owner_id,
        context_id=item.context_id,
        target=str(action.pk),
        details={"aprovada": approve},
    )
    return "", render.content(render.outcome(action))
