"""Ditado. A transcrição é feita no próprio servidor, pelo serviço `voice`, que não tem internet."""

import base64
import http.client
import json
from datetime import timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.utils import timezone

from apps.core.crypto import decrypt, encrypt
from apps.voice.models import Preferences, Recording

MAX_AUDIO = 10 * 1024**2
TIMEOUT = 180  # um áudio por vez, e cada um tem o próprio limite no serviço
KINDS = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/aac"}


class Unavailable(Exception):
    """O serviço não respondeu ou está ocupado. O chat por texto não depende dele."""


class Unusable(Exception):
    """Este áudio não serve. O motivo é mostrado ao dono."""


def preferences(owner_id) -> Preferences:
    return Preferences.objects.filter(owner_id=owner_id).first() or Preferences(owner_id=owner_id)


def transcribe(data: bytes) -> tuple[str, float]:
    """Pode levar vários segundos: chame fora de transação."""
    connection = http.client.HTTPConnection(urlsplit(settings.VOICE_URL).netloc, timeout=TIMEOUT)
    try:
        connection.request("POST", "/transcribe", data)
        response = connection.getresponse()
        result = json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise Unavailable("A transcrição não está disponível agora.") from exc
    finally:
        connection.close()
    if response.status == 422:
        raise Unusable(result["error"])
    if response.status != 200:
        raise Unavailable(result.get("error") or "A transcrição não está disponível agora.")
    return result["text"], result["seconds"]


def keep(context, data: bytes, kind: str, text: str, seconds: float) -> Recording | None:
    """Guarda só se o dono pediu, e nunca em contexto que espera autorização formal."""
    if context.is_blocked or not preferences(context.owner_id).keep_days:
        return None
    return Recording.objects.create(
        owner_id=context.owner_id,
        context=context,
        audio=encrypt(base64.b64encode(data).decode()),
        kind=kind,
        seconds=seconds,
        text=text,
    )


def audio(recording: Recording) -> bytes:
    return base64.b64decode(decrypt(recording.audio))


def expire(owner_id) -> int:
    """Apaga o que passou do prazo atual. Chame no escopo do dono."""
    limit = timezone.now() - timedelta(days=preferences(owner_id).keep_days)
    return Recording.objects.filter(owner_id=owner_id, created_at__lte=limit).delete()[0]
