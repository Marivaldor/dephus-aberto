"""Telegram fictício para desenvolvimento e testes, guardado no Redis. Não usa rede.

O comando `telegram_simulado` faz o papel do celular do dono."""

import json
import time

from apps.chat.stream import client as redis
from apps.telegram.client import read

PREFIX = "telegram:simulado:"
UPDATES, MESSAGES, ANSWERS, FAULTS, SEQUENCE = (
    PREFIX + name for name in ("entrada", "mensagens", "toques", "falhas", "numero")
)
TTL = 86400


def call(token: str, method: str, **params):
    if "RECUSADO" in token:
        return read(401, {"ok": False, "error_code": 401})
    if method in ("sendMessage", "editMessageText") and (fault := redis().lpop(FAULTS)):
        read(int(fault), {"ok": False, "parameters": {"retry_after": 2}})
    return METHODS[method](token, params)


def _number() -> int:
    return redis().incr(SEQUENCE)


def _get_me(token, params):
    return {"id": 1, "is_bot": True, "first_name": "Dephus", "username": "dephus_simulado_bot"}


def _webhook(token, params):
    return {"url": "https://outro.example/gancho" if "GANCHO" in token else ""}


def _updates(token, params):
    end = time.monotonic() + min(params.get("timeout", 0), 3)
    while True:
        found = [json.loads(item) for item in redis().lrange(UPDATES, 0, -1)]
        fresh = [item for item in found if item["update_id"] >= params.get("offset", 0)]
        for _ in range(len(found) - len(fresh)):
            redis().lpop(UPDATES)
        if fresh or time.monotonic() >= end:
            return fresh
        time.sleep(0.2)


def _keep(number: int, params) -> dict:
    buttons = params.get("reply_markup", {}).get("inline_keyboard", [])
    message = {"message_id": number, "chat": params["chat_id"], "text": params["text"]}
    message["buttons"] = [button for row in buttons for button in row]
    redis().hset(MESSAGES, number, json.dumps(message, ensure_ascii=False))
    redis().expire(MESSAGES, TTL)
    return {"message_id": number}


def _send(token, params):
    return _keep(_number(), params)


def _edit(token, params):
    return _keep(params["message_id"], params)


def _answer(token, params):
    redis().rpush(ANSWERS, params.get("text", ""))
    redis().expire(ANSWERS, TTL)
    return True


METHODS = {
    "getMe": _get_me,
    "getWebhookInfo": _webhook,
    "getUpdates": _updates,
    "sendMessage": _send,
    "editMessageText": _edit,
    "answerCallbackQuery": _answer,
}


# O lado do celular.


def messages() -> list[dict]:
    found = [json.loads(item) for item in redis().hvals(MESSAGES)]
    return sorted(found, key=lambda item: item["message_id"])


def _person(who: int) -> dict:
    return {"id": who, "is_bot": False, "first_name": "Conta de teste"}


def _receive(**update) -> None:
    redis().rpush(UPDATES, json.dumps({"update_id": _number(), **update}))
    redis().expire(UPDATES, TTL)


def write(text: str, who: int = 1000, group: bool = False) -> None:
    chat = {"id": -who, "type": "group"} if group else {"id": who, "type": "private"}
    _receive(message={"message_id": _number(), "from": _person(who), "chat": chat, "text": text})


def tap(label: str, who: int = 1000) -> bool:
    """Toca no botão mais recente com esse texto."""
    for message in reversed(messages()):
        for button in message["buttons"]:
            if label in button["text"]:
                place = {
                    "message_id": message["message_id"],
                    "chat": {"id": message["chat"], "type": "private"},
                }
                query = {"id": str(_number()), "from": _person(who), "message": place}
                _receive(callback_query={**query, "data": button["callback_data"]})
                return True
    return False


def fail(status: int) -> None:
    """O próximo envio recebe este erro."""
    redis().rpush(FAULTS, status)


def reset() -> None:
    redis().delete(UPDATES, MESSAGES, ANSWERS, FAULTS)
