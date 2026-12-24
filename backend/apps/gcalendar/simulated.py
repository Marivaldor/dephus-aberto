"""Google Agenda fictício para desenvolvimento e testes, guardado no cache. Não usa rede.

Responde nos mesmos endereços, com o mesmo formato e os mesmos códigos usados pelo cliente. O
comando `google_agenda_simulado` muda o que ele contém e provoca falhas."""

import json
import re
from datetime import datetime, time, timedelta
from urllib.parse import parse_qsl, unquote, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from django.core.cache import cache
from django.utils import timezone

from apps.gcalendar.client import AUDIENCE, GRANT, WRITE, Failure

KEY = "google-agenda:simulado"
TTL = 7 * 86400
MAIN = "dono@exemplo.com"
TEAM = "equipe-ficticia@group.calendar.google.com"
EMAIL = "dephus@projeto-ficticio.iam.gserviceaccount.com"
BANNED = {"timeMin", "timeMax", "updatedMin", "orderBy", "q", "iCalUID"}


def key_file(email=EMAIL) -> str:
    """Arquivo no formato do Google, com um par gerado na hora. Não abre conta alguma."""
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    return json.dumps(
        {
            "type": "service_account",
            "project_id": "projeto-ficticio",
            "private_key_id": "chave-ficticia",
            "private_key": pem.decode(),
            "client_email": email,
            "token_uri": AUDIENCE,
        }
    )


def at(days: int, hour: int, minute=0) -> datetime:
    day = timezone.localdate() + timedelta(days=days)
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def _initial() -> dict:
    state = {"version": 1, "next": 0, "oldest": 0, "faults": [], "writes": 0, "calendars": {}}
    for key, name, role in ((MAIN, "Agenda do dono", "writer"), (TEAM, "Equipe", "reader")):
        state["calendars"][key] = {"summary": name, "accessRole": role, "events": {}}
    _put(state, MAIN, "Dentista", at(1, 9), at(1, 10), location="Centro")
    _put(state, MAIN, "Feriado", at(2, 0), at(3, 0), all_day=True, transparency="transparent")
    series = {"recurringEventId": "serie", "iCalUID": "serie@google.com"}
    for week in range(3):
        start = at(3 + 7 * week, 14)
        _put(state, TEAM, "Alinhamento", start, start + timedelta(hours=1), **series)
    return state


def _put(state, calendar, title, start, end, *, all_day=False, key="", **fields) -> dict:
    state["next"] += 1
    state["version"] += 1
    key = key or f"evento{state['next']}"

    def moment(value):
        local = timezone.localtime(value)
        return {"date": f"{local:%Y-%m-%d}"} if all_day else {"dateTime": local.isoformat()}

    row = {
        "id": key,
        "status": "confirmed",
        "summary": title,
        "start": moment(start),
        "end": moment(end),
        "eventType": "default",
        "iCalUID": f"{key}@google.com",
        "htmlLink": f"https://www.google.com/calendar/event?eid={key}",
        "version": state["version"],
        **fields,
    }
    state["calendars"][calendar]["events"][key] = row
    return row


def load() -> dict:
    return cache.get(KEY) or _initial()


def save(state: dict) -> None:
    cache.set(KEY, state, TTL)


def reset() -> None:
    cache.delete(KEY)


def _error(status: int, reason: str):
    return status, {}, {"error": {"code": status, "errors": [{"reason": reason}]}}


def answer(method: str, url: str, headers: dict, data: bytes | None):
    state, address = load(), urlsplit(url)
    if address.path.endswith("/token"):
        place = "TOKEN"
    else:
        place = method
    fault = next((f for f in state["faults"] if f["method"] == place), None)
    if fault:
        state["faults"].remove(fault)
        save(state)
        match fault["kind"]:
            case "fora":
                raise Failure("fora", "Sem conexão com o Google.")
            case "ritmo":
                return 429, {"retry-after": "2"}, {}
            case "chave":
                return _error(401, "authError") if place != "TOKEN" else _refused()
            case "desligada":
                return _error(403, "accessNotConfigured")
            case "perdido":  # não chegou, e quem enviou não sabe
                raise Failure("incerto", "O Google não confirmou o pedido.")
    if place == "TOKEN":
        result = _token(dict(parse_qsl((data or b"").decode())))
    else:
        scope = headers["Authorization"].removeprefix("Bearer ficticio:")
        body = json.loads(data) if data else {}
        params = dict(parse_qsl(address.query))
        result = _route(state, method, address.path, params, body, scope)
        save(state)
    if fault:  # "incerto": chegou, mas a confirmação se perdeu
        raise Failure("incerto", "O Google não confirmou o pedido.")
    return result


def _refused():
    return 400, {}, {"error": "invalid_grant"}


def _token(form: dict):
    claims = jwt.decode(form["assertion"], options={"verify_signature": False})
    good = form["grant_type"] == GRANT and claims["aud"] == AUDIENCE
    if not good or claims["exp"] - claims["iat"] > 3600 or "recusada" in claims["iss"]:
        return _refused()
    token = f"ficticio:{claims['scope']}"
    return 200, {}, {"access_token": token, "expires_in": 3600, "token_type": "Bearer"}


def _route(state, method, path, params, body, scope):
    match = re.fullmatch(r".*/calendars/([^/]+)/events(?:/([^/]+))?", path)
    calendar = match and state["calendars"].get(unquote(match[1]))
    if not calendar:
        return _error(404, "notFound")
    if match[2]:
        found = calendar["events"].get(match[2])
        return (200, {}, found) if found else _error(404, "notFound")
    if method == "GET":
        return _list(state, calendar, params)
    if scope != WRITE:
        return _error(403, "insufficientPermissions")
    if calendar["accessRole"] not in ("writer", "owner"):
        return _error(403, "requiredAccessLevel")
    if body["id"] in calendar["events"]:
        return _error(409, "duplicate")
    state["writes"] += 1
    start, end = (datetime.fromisoformat(body[k]["dateTime"]) for k in ("start", "end"))
    place = {"key": body["id"], "location": body.get("location", "")}
    return 200, {}, _put(state, unquote(match[1]), body["summary"], start, end, **place)


def _list(state, calendar, params):
    rows = sorted(calendar["events"].values(), key=lambda r: r["version"])
    if token := params.get("syncToken"):
        if BANNED & params.keys():
            return _error(400, "invalid")
        if int(token) < state["oldest"]:
            return _error(410, "fullSyncRequired")
        rows = [r for r in rows if r["version"] > int(token)]
    else:
        start, end = (datetime.fromisoformat(params[k]) for k in ("timeMin", "timeMax"))
        rows = [r for r in rows if r["status"] != "cancelled"]
        rows = [r for r in rows if _when(r["start"]) < end and _when(r["end"]) > start]
    size, first = int(params["maxResults"]), int(params.get("pageToken", 0))
    page = {k: calendar[k] for k in ("summary", "accessRole")} | {"items": rows[first:][:size]}
    if first + size < len(rows):
        return 200, {}, page | {"nextPageToken": str(first + size)}
    return 200, {}, page | {"nextSyncToken": str(state["version"])}


def _when(value: dict) -> datetime:
    if "dateTime" in value:
        return datetime.fromisoformat(value["dateTime"])
    return timezone.make_aware(datetime.fromisoformat(value["date"]))


# O que acontece do lado de fora.


def add(title: str, start: datetime, end: datetime, calendar=MAIN, **fields) -> str:
    state = load()
    key = _put(state, calendar, title, start, end, **fields)["id"]
    save(state)
    return key


def change(key: str, calendar=MAIN, **fields) -> None:
    state = load()
    state["version"] += 1
    state["calendars"][calendar]["events"][key] |= {**fields, "version": state["version"]}
    save(state)


def cancel(key: str, calendar=MAIN) -> None:
    """O Google só garante o código de um compromisso cancelado."""
    state = load()
    state["version"] += 1
    row = {"id": key, "status": "cancelled", "version": state["version"]}
    state["calendars"][calendar]["events"][key] = row
    save(state)


def share(calendar: str, role: str) -> None:
    """Muda o acesso da conta de serviço. Vazio desfaz o compartilhamento."""
    state = load()
    if role:
        new = {"summary": calendar, "events": {}}
        state["calendars"].setdefault(calendar, new)["accessRole"] = role
    else:
        state["calendars"].pop(calendar, None)
    save(state)


def expire() -> None:
    """Os marcadores de leitura incremental deixam de valer."""
    state = load()
    state["version"] += 1
    state["oldest"] = state["version"]
    save(state)


def fail(kind: str, method="GET") -> None:
    """A próxima chamada desse tipo (GET, POST ou TOKEN) falha."""
    state = load()
    state["faults"].append({"kind": kind, "method": method})
    save(state)
