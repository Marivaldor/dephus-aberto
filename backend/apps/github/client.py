"""Chamadas à API REST do GitHub: https://docs.github.com/rest

Só os endereços usados aqui foram conferidos na documentação e na descrição oficial da API
(github/rest-api-description), na versão indicada em VERSION."""

import json
import time
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlencode, urlsplit

from django.conf import settings

VERSION = "2026-03-10"
TIMEOUT = 20
MAX_BODY = 12 * 1024**2
PER_PAGE = 100
MAX_WAIT = 3600


class Failure(Exception):
    """`kind`:
    chave      o token não vale mais
    ritmo      limite de uso; tentar depois de `wait` segundos
    negado     o token não alcança o que foi pedido, ou ele não existe
    recusado   o pedido não foi aceito, repetir não adianta
    fora       não houve conexão, então nada foi enviado
    incerto    o pedido saiu, mas não houve confirmação
    O texto pode ser mostrado ao dono."""

    def __init__(self, kind: str, message: str, wait: int = 0):
        super().__init__(message)
        self.kind, self.wait = kind, wait


class Client:
    def __init__(self, token: str):
        self._token = token

    def get(self, path: str, **params):
        target = f"{path}?{urlencode(params)}" if params else path
        status, headers, answer = self._send("GET", target)
        if status in (301, 302, 307):  # repositório renomeado: só segue dentro da própria API
            place, home = urlsplit(headers.get("location", "")), urlsplit(settings.GITHUB_URL)
            if (place.scheme, place.netloc) != (home.scheme, home.netloc):
                raise Failure("negado", "O GitHub indicou um endereço desconhecido.")
            target = f"{place.path}?{place.query}" if place.query else place.path
            status, headers, answer = self._send("GET", target)
        return read(status, headers, answer)

    def pages(self, path: str, limit: int, **params) -> tuple[list, bool]:
        """Até `limit` páginas. O segundo valor diz se ficou algo de fora."""
        found = []
        for page in range(1, limit + 1):
            part = self.get(path, per_page=PER_PAGE, page=page, **params)
            found += expect(part, list)
            if len(part) < PER_PAGE:
                return found, False
        return found, True

    def post(self, path: str, body: dict):
        return read(*self._send("POST", path, body))

    def _send(self, method: str, target: str, body: dict | None = None):
        if settings.AI_SIMULATED:  # um token real gravado no modo de teste nunca sai daqui
            from apps.github import simulated

            return simulated.answer(self._token, method, target, body)
        address = urlsplit(settings.GITHUB_URL)
        kind = HTTPSConnection if address.scheme == "https" else HTTPConnection
        connection = kind(address.netloc, timeout=TIMEOUT)
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "User-Agent": "dephus",
            "X-GitHub-Api-Version": VERSION,
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            try:
                connection.connect()
            except OSError:
                raise Failure("fora", "Sem conexão com o GitHub.") from None
            try:
                data = None if body is None else json.dumps(body).encode()
                connection.request(method, target, data, headers)
                response = connection.getresponse()
                content = response.read(MAX_BODY + 1)
            except (OSError, HTTPException):
                raise Failure("incerto", "O GitHub não confirmou o pedido.") from None
        finally:
            connection.close()
        try:
            answer = json.loads(content) if len(content) <= MAX_BODY else None
        except ValueError:
            answer = None
        return response.status, {k.lower(): v for k, v in response.getheaders()}, answer


def expect(value, kind: type):
    if not isinstance(value, kind):
        raise Failure("incerto", "O GitHub devolveu uma resposta inválida.")
    return value


def _number(text) -> int | None:
    return int(text) if isinstance(text, str) and text.isdecimal() else None


def _limited(status: int, headers: dict, message: str) -> int:
    """Segundos de espera pedidos, ou 0 quando a recusa não é por limite de uso."""
    if status not in (403, 429):
        return 0
    wait = _number(headers.get("retry-after"))
    if wait is None and headers.get("x-ratelimit-remaining") == "0":
        reset = _number(headers.get("x-ratelimit-reset"))
        wait = reset and reset - int(time.time()) + 1
    if wait is None and (status == 429 or "rate limit" in message.lower()):
        wait = 60  # sem prazo informado, a documentação pede ao menos um minuto
    return 0 if wait is None else min(MAX_WAIT, max(1, wait))


def read(status: int, headers: dict, answer):
    if 200 <= status < 300:
        return expect(answer, dict | list)
    message = str(answer.get("message", "")) if isinstance(answer, dict) else ""
    if wait := _limited(status, headers, message):
        raise Failure("ritmo", "O GitHub pediu uma pausa nas consultas.", wait)
    if status == 401:
        raise Failure("chave", "O GitHub recusou o token. Ele pode ter vencido ou sido revogado.")
    if status in (403, 404):
        raise Failure("negado", "O token não tem acesso a isto, ou o endereço não existe mais.")
    if status >= 500:
        raise Failure("incerto", "O GitHub está com falha.")
    raise Failure("recusado", "O GitHub não aceitou o pedido.")
