"""Eventos da resposta em um Redis Stream. Quem perde a conexão retoma do último evento."""

import json
from functools import lru_cache

import redis
from django.conf import settings

EVENTS_TTL = 3600
ALIVE_TTL = 60  # uma ferramenta pode levar até 45 segundos sem dar sinal


@lru_cache
def client() -> redis.Redis:
    return redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)


def _key(kind: str, message_id) -> str:
    return f"chat:{kind}:{message_id}"


def publish(message_id, event: str, data: str = "") -> None:
    key = _key("events", message_id)
    pipe = client().pipeline()
    pipe.xadd(key, {"event": event, "data": json.dumps(data, ensure_ascii=False)})
    pipe.expire(key, EVENTS_TTL)
    pipe.execute()


def read(message_id, last_id: str, block_ms: int) -> list[tuple[str, dict]]:
    found = client().xread({_key("events", message_id): last_id}, block=block_ms, count=200)
    return found[0][1] if found else []


def request_stop(message_id) -> None:
    client().set(_key("stop", message_id), "1", ex=EVENTS_TTL)


def stop_requested(message_id) -> bool:
    return bool(client().exists(_key("stop", message_id)))


def beat(message_id) -> bool:
    """Avisa que a geração segue viva e devolve False se o dono pediu para parar."""
    pipe = client().pipeline()
    pipe.set(_key("alive", message_id), "1", ex=ALIVE_TTL)
    pipe.exists(_key("stop", message_id))
    return not pipe.execute()[1]


def is_alive(message_id) -> bool:
    return bool(client().exists(_key("alive", message_id)))
