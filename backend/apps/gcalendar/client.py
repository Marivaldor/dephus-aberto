"""Chamadas à API do Google Agenda, com a chave de uma conta de serviço.

Endereços, campos e códigos conferidos na descrição oficial da API (calendar/v3, revisão 20261216) e
na documentação: https://developers.google.com/workspace/calendar/api"""

import json
import time
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import quote, urlencode, urlsplit

import jwt
from django.conf import settings

READ = "https://www.googleapis.com/auth/calendar.events.readonly"
WRITE = "https://www.googleapis.com/auth/calendar.events"
AUDIENCE = "https://oauth2.googleapis.com/token"
GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"
TIMEOUT = 20
MAX_BODY = 12 * 1024**2
MAX_WAIT = 3600
RATE = {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"}
DISABLED = {"accessNotConfigured", "SERVICE_DISABLED"}


class Failure(Exception):
    """`kind`:
    chave      a chave não vale mais, ou a API está desligada no projeto
    ritmo      limite de uso; tentar depois de `wait` segundos
    negado     a conta de serviço não alcança o que foi pedido, ou ele não existe
    vencido    a leitura incremental não pode continuar: ler tudo de novo
    repetido   já existe um compromisso com este código
    recusado   o pedido não foi aceito, repetir não adianta
    fora       nada foi enviado
    incerto    o pedido saiu, mas não houve confirmação
    O texto pode ser mostrado ao dono."""

    def __init__(self, kind: str, message: str, wait: int = 0):
        super().__init__(message)
        self.kind, self.wait = kind, wait


def exchange(method: str, url: str, headers: dict, data: bytes | None = None):
    """Uma ida ao Google: código, cabeçalhos e resposta em JSON, ou None se não for JSON."""
    if settings.AI_SIMULATED:  # uma chave real gravada no modo de teste nunca sai daqui
        from apps.gcalendar import simulated

        return simulated.answer(method, url, headers, data)
    address = urlsplit(url)
    kind = HTTPSConnection if address.scheme == "https" else HTTPConnection
    connection = kind(address.netloc, timeout=TIMEOUT)
    target = f"{address.path}?{address.query}" if address.query else address.path
    try:
        try:
            connection.connect()
        except OSError:
            raise Failure("fora", "Sem conexão com o Google.") from None
        try:
            connection.request(method, target, data, {"User-Agent": "dephus", **headers})
            response = connection.getresponse()
            content = response.read(MAX_BODY + 1)
        except (OSError, HTTPException):
            raise Failure("incerto", "O Google não confirmou o pedido.") from None
    finally:
        connection.close()
    try:
        answer = json.loads(content) if len(content) <= MAX_BODY else None
    except ValueError:
        answer = None
    return response.status, {k.lower(): v for k, v in response.getheaders()}, answer


class Client:
    """Pede só a permissão de leitura, exceto quando há algo aprovado para escrever."""

    def __init__(self, key: dict):
        self._key = key
        self._tokens: dict[str, str] = {}

    def login(self, scope: str = READ) -> str:
        if scope not in self._tokens:
            now = int(time.time())
            claims = {"iss": self._key["email"], "scope": scope, "aud": AUDIENCE}
            assertion = jwt.encode(
                {**claims, "iat": now, "exp": now + 3600},
                self._key["private_key"],
                algorithm="RS256",
                headers={"kid": self._key["key_id"]},
            )
            body = urlencode({"grant_type": GRANT, "assertion": assertion}).encode()
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            try:
                self._tokens[scope] = _token(
                    *exchange("POST", settings.GOOGLE_TOKEN_URL, headers, body)
                )
            except Failure as exc:
                if exc.kind == "incerto":  # é só a entrada: nada foi pedido à agenda ainda
                    raise Failure("fora", str(exc)) from None
                raise
        return self._tokens[scope]

    def _call(self, scope: str, method: str, path: str, params: dict, body: dict | None = None):
        headers = {"Authorization": f"Bearer {self.login(scope)}", "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        url = f"{settings.GOOGLE_CALENDAR_URL}{path}"
        if params:
            url += f"?{urlencode(params)}"
        return read(*exchange(method, url, headers, data))

    def events(self, calendar: str, **params) -> dict:
        return self._call(READ, "GET", f"/calendars/{quote(calendar, safe='')}/events", params)

    def event(self, calendar: str, event: str) -> dict:
        path = f"/calendars/{quote(calendar, safe='')}/events/{quote(event, safe='')}"
        return self._call(READ, "GET", path, {"fields": "id,status,htmlLink", "maxAttendees": 1})

    def insert(self, calendar: str, body: dict) -> dict:
        path = f"/calendars/{quote(calendar, safe='')}/events"
        params = {"sendUpdates": "none", "fields": "id,status,htmlLink"}
        return self._call(WRITE, "POST", path, params, body)


def _wait(headers: dict) -> int:
    asked = headers.get("retry-after", "")
    return min(MAX_WAIT, max(1, int(asked))) if asked.isdecimal() else 60


def _token(status: int, headers: dict, answer) -> str:
    fields = answer if isinstance(answer, dict) else {}
    if status == 429:
        raise Failure("ritmo", "O Google pediu uma pausa.", _wait(headers))
    if 400 <= status < 500:
        reason = str(fields.get("error", ""))
        if reason == "invalid_grant":
            raise Failure(
                "chave",
                "O Google recusou a chave. Ela pode ter sido apagada, ou o relógio do servidor "
                "está errado.",
            )
        raise Failure("chave", "O Google recusou a conta de serviço ou a chave dela.")
    token = fields.get("access_token")
    if status != 200 or not isinstance(token, str) or not token.isascii():
        raise Failure("fora", "O Google está com falha.")
    return token


def _reasons(answer) -> set[str]:
    error = answer.get("error") if isinstance(answer, dict) else None
    if not isinstance(error, dict):
        return set()
    parts = [*(error.get("errors") or []), *(error.get("details") or [])]
    return {str(p.get("reason", "")) for p in parts if isinstance(p, dict)}


def read(status: int, headers: dict, answer) -> dict:
    if 200 <= status < 300:
        if not isinstance(answer, dict):
            raise Failure("incerto", "O Google devolveu uma resposta inválida.")
        return answer
    reasons = _reasons(answer)
    if status == 429 or (status == 403 and reasons & RATE):
        raise Failure("ritmo", "O Google pediu uma pausa nas consultas.", _wait(headers))
    if status == 403 and reasons & DISABLED:
        raise Failure("chave", "Ative a Google Calendar API no projeto da conta de serviço.")
    if status == 401:
        raise Failure("chave", "O Google recusou o acesso da conta de serviço.")
    if status in (403, 404):
        raise Failure(
            "negado",
            "O Google não dá este acesso à conta de serviço. Confira o compartilhamento e o "
            "código do calendário.",
        )
    if status == 409:
        raise Failure("repetido", "Já existe um compromisso com este código.")
    if status == 410:
        raise Failure("vencido", "O Google pediu uma leitura completa.")
    if status >= 500:
        raise Failure("incerto", "O Google está com falha.")
    raise Failure("recusado", "O Google não aceitou o pedido.")
