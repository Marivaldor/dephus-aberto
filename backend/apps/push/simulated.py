"""Firebase fictício para desenvolvimento e testes, guardado no cache. Não usa rede.

O código do aparelho escolhe a resposta: `desinstalado...`, `recusado...` ou qualquer outro."""

import json

from django.core.cache import cache

from apps.gcalendar.simulated import EMAIL, key_file  # noqa: F401

KEY = "celular:simulado"
FAULT = "celular:simulado:falha"
PROJECT = "projeto-ficticio"


def app_file(package="app.dephus.dephus", project=PROJECT) -> str:
    client = {
        "client_info": {
            "mobilesdk_app_id": "1:123456789012:android:abcdef0123456789",
            "android_client_info": {"package_name": package},
        },
        "api_key": [{"current_key": "chave-publica-ficticia"}],
    }
    info = {"project_number": "123456789012", "project_id": project}
    return json.dumps({"project_info": info, "client": [client]})


def sent() -> list[dict]:
    return cache.get(KEY, [])


def fail(status: int, code: str, headers: dict | None = None) -> None:
    """A próxima chamada falha."""
    cache.set(FAULT, (status, headers or {}, _error(status, code)), 3600)


def _error(status: int, code: str) -> dict:
    kind = "type.googleapis.com/google.firebase.fcm.v1.FcmError"
    return {"error": {"code": status, "details": [{"@type": kind, "errorCode": code}]}}


def answer(url: str, headers: dict, data: bytes):
    if fault := cache.get(FAULT):
        cache.delete(FAULT)
        return fault
    if not headers["Authorization"].endswith("/auth/firebase.messaging"):
        return 403, {}, _error(403, "PERMISSION_DENIED")
    if not url.endswith(f"/v1/projects/{PROJECT}/messages:send"):
        return 404, {}, {}
    message = json.loads(data)["message"]
    if message["fid"].startswith("desinstalado"):
        return 404, {}, _error(404, "UNREGISTERED")
    if message["fid"].startswith("recusado"):
        return 400, {}, _error(400, "INVALID_ARGUMENT")
    cache.set(KEY, [*sent(), message], 86400)
    return 200, {}, {"name": f"projects/{PROJECT}/messages/{len(sent())}"}
