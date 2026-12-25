"""Envio pelo Firebase Cloud Messaging, com a chave de uma conta de serviço.

Endereço e campos conferidos na descrição oficial da API (fcm v1, revisão 20261211) e os códigos em
https://firebase.google.com/docs/cloud-messaging/error-codes. O destino é o `fid`: o campo `token`,
mais antigo, foi descontinuado."""

import json

from django.conf import settings

from apps.gcalendar import client as google
from apps.gcalendar.client import Failure

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
CHANNEL = "avisos"
TTL = 86400  # um aviso que não chegou em um dia já aparece no resumo


class Gone(Exception):
    """O aplicativo foi desinstalado, saiu, ou pertence a outro projeto."""


def message(fid: str, count: int) -> dict:
    """Só a quantidade. Quem lê a tela bloqueada, e o Google, não ficam sabendo do assunto."""
    body = "Você tem 1 aviso novo." if count == 1 else f"Você tem {count} avisos novos."
    return {
        "fid": fid,
        "notification": {"title": "Dephus", "body": body},
        # O aviso seguinte ocupa o lugar do anterior, então repetir um envio não enche a tela.
        "android": {
            "collapseKey": CHANNEL,
            "priority": "HIGH",
            "ttl": f"{TTL}s",
            "notification": {"channelId": CHANNEL, "tag": CHANNEL},
        },
    }


class Sender:
    def __init__(self, key: dict, project: str):
        self._login, self._project = google.Client(key), project

    def send(self, fid: str, count: int) -> None:
        url = f"{settings.FIREBASE_URL}/projects/{self._project}/messages:send"
        headers = {
            "Authorization": f"Bearer {self._login.login(SCOPE)}",
            "Content-Type": "application/json",
        }
        data = json.dumps({"message": message(fid, count)}).encode()
        if settings.AI_SIMULATED:
            from apps.push import simulated

            read(*simulated.answer(url, headers, data))
        else:
            read(*google.exchange("POST", url, headers, data))


def _code(answer) -> str:
    """O código próprio do Firebase vem nos detalhes; o de cima é o genérico do Google."""
    error = answer.get("error") if isinstance(answer, dict) else None
    if not isinstance(error, dict):
        return ""
    details = error.get("details")
    for part in details if isinstance(details, list) else []:
        if isinstance(part, dict) and (part.get("errorCode") or part.get("reason")):
            return str(part.get("errorCode") or part["reason"])
    return str(error.get("status", ""))


def read(status: int, headers: dict, answer) -> None:
    if 200 <= status < 300:
        return
    code = _code(answer)
    if code in ("UNREGISTERED", "SENDER_ID_MISMATCH"):
        raise Gone
    if code == "SERVICE_DISABLED":
        raise Failure("chave", "Ative a Firebase Cloud Messaging API no projeto.")
    if status in (401, 403, 404):
        raise Failure("chave", "O Firebase recusou a chave para este projeto.")
    if status == 429:
        raise Failure("ritmo", "O Firebase pediu uma pausa.", max(60, google._wait(headers)))
    if status >= 500:
        asked = "retry-after" in headers
        raise Failure("fora", "O Firebase está com falha.", google._wait(headers) if asked else 0)
    raise Failure("recusado", "O Firebase não aceitou o aviso.")
