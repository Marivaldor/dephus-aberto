"""Leitura contínua do Telegram. O Dephus busca as mensagens, então nenhuma porta é aberta."""

import logging
from datetime import timedelta

from django.utils import timezone

from apps.audit.services import record
from apps.core.crypto import decrypt
from apps.core.db import data_scope
from apps.telegram import client, inbox, outbox
from apps.telegram.client import Bot, Failure
from apps.telegram.models import Connection, State
from apps.telegram.services import Gone, lock, pulse

logger = logging.getLogger(__name__)

WAIT, WAIT_BUSY = 8, 1  # segundos à espera de mensagem; menos quando há resposta a caminho
MAX_CONFLICTS = 3
RUNNING = [State.CHECKING, State.READY, State.LINKED]


def cycle(owner_id) -> bool:
    """Uma volta: envia, espera por mensagens e trata. Devolve False se não há o que fazer."""
    with data_scope(owner_id):
        connection = Connection.objects.filter(owner_id=owner_id, state__in=RUNNING).first()
    if connection is None:
        return False
    pulse(owner_id)
    if connection.retry_at and connection.retry_at > timezone.now():
        return False
    mark, bot = connection.token, client.bot(decrypt(connection.token))
    try:
        try:
            if connection.state == State.CHECKING:
                _check(owner_id, mark, bot)
            busy = outbox.run(owner_id, mark, bot)
            for update in _updates(bot, connection.offset, WAIT_BUSY if busy else WAIT):
                inbox.handle(owner_id, mark, update, bot)
        except Failure as exc:
            _failed(owner_id, mark, exc)
        else:
            if connection.failures:
                with data_scope(owner_id):
                    current = lock(owner_id, mark)
                    current.failures, current.error, current.retry_at = 0, "", None
                    current.save()
    except Gone:  # o dono trocou ou desconectou no meio da volta
        logger.info("Conexão com o Telegram alterada durante a leitura")
    return True


def _updates(bot: Bot, offset: int, wait: int) -> list[dict]:
    found = bot(
        "getUpdates", offset=offset, timeout=wait, allowed_updates=["message", "callback_query"]
    )
    return found if isinstance(found, list) else []


def _check(owner_id, mark, bot: Bot) -> None:
    me = bot("getMe")
    taken = bot("getWebhookInfo").get("url")
    with data_scope(owner_id):
        connection = lock(owner_id, mark)
        connection.bot_username = str(me.get("username") or "")[:64]
        if taken:
            # Não desliga o que é de outro sistema: o dono decide.
            connection.state = State.BLOCKED
            connection.error = "Este bot já atende outro sistema. Crie um só para o Dephus."
        else:
            connection.state = State.LINKED if connection.chat_id else State.READY
        connection.save()
    if taken:
        raise Gone


def _failed(owner_id, mark, failure: Failure) -> None:
    with data_scope(owner_id):
        connection = lock(owner_id, mark)
        connection.failures = min(connection.failures + 1, 100)
        connection.error = str(failure)
        if failure.kind == "chave":
            connection.token, connection.chat_id = "", None
            connection.state = State.REVOKED
            record("telegram.token_recusado", user_id=owner_id)
        elif failure.kind == "conflito" and connection.failures >= MAX_CONFLICTS:
            connection.state = State.BLOCKED
        else:
            wait = failure.wait or min(5 * 2 ** (connection.failures - 1), 300)
            connection.retry_at = timezone.now() + timedelta(seconds=wait)
        connection.save()
    logger.warning("Telegram: %s", failure)
