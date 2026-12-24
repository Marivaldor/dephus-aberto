"""Chamadas à Bot API do Telegram: https://core.telegram.org/bots/api

O token faz parte do endereço. Por isso nenhum erro daqui carrega o endereço chamado."""

import json
from collections.abc import Callable
from functools import partial
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from django.conf import settings

TIMEOUT = 15
MAX_BODY = 8 * 1024**2


class Failure(Exception):
    """`kind`:
    chave      o token não vale mais
    bloqueado  a conta bloqueou o bot
    conflito   outro programa lê o mesmo bot
    ritmo      limite de envio; tentar depois de `wait` segundos
    recusado   o pedido não foi aceito, repetir não adianta
    fora       não houve conexão, então nada foi enviado
    incerto    o pedido saiu, mas não houve confirmação
    O texto pode ser mostrado ao dono."""

    def __init__(self, kind: str, message: str, wait: int = 0):
        super().__init__(message)
        self.kind, self.wait = kind, wait


Bot = Callable[..., object]  # bot("sendMessage", chat_id=..., text=...)


def bot(token: str) -> Bot:
    if settings.AI_SIMULATED:  # um token real gravado no modo de teste nunca sai daqui
        from apps.telegram import simulated

        return partial(simulated.call, token)
    return partial(_call, token)


def _call(token: str, method: str, **params):
    address = urlsplit(settings.TELEGRAM_URL)
    kind = HTTPSConnection if address.scheme == "https" else HTTPConnection
    connection = kind(address.netloc, timeout=TIMEOUT + params.get("timeout", 0))
    try:
        try:
            connection.connect()
        except OSError:
            raise Failure("fora", "Sem conexão com o Telegram.") from None
        try:
            connection.request(
                "POST",
                f"/bot{token}/{method}",
                json.dumps(params).encode(),
                {"Content-Type": "application/json"},
            )
            response = connection.getresponse()
            content = response.read(MAX_BODY + 1)
            answer = json.loads(content) if len(content) <= MAX_BODY else None
        except (OSError, HTTPException, ValueError):
            raise Failure("incerto", "O Telegram não confirmou o pedido.") from None
    finally:
        connection.close()
    return read(response.status, answer)


def read(status: int, answer):
    if not isinstance(answer, dict):
        raise Failure("incerto", "O Telegram devolveu uma resposta inválida.")
    if answer.get("ok") is True:
        return answer.get("result")
    match status:
        case 401 | 404:
            raise Failure("chave", "O Telegram recusou o token do bot.")
        case 403:
            raise Failure("bloqueado", "A conta bloqueou o bot no Telegram.")
        case 409:
            raise Failure("conflito", "Outro programa está lendo as mensagens deste bot.")
        case 429:
            extra = answer.get("parameters")
            wait = extra.get("retry_after") if isinstance(extra, dict) else None
            wait = wait if isinstance(wait, int) and 0 < wait < 86400 else 30
            raise Failure("ritmo", "O Telegram pediu uma pausa nos envios.", wait)
        case _ if status >= 500:
            raise Failure("incerto", "O Telegram está com falha.")
    if "not modified" in str(answer.get("description")):
        return True  # a edição já tinha sido feita
    raise Failure("recusado", "O Telegram não aceitou o pedido.")
