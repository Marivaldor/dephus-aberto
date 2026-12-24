"""Chamadas à API do Notion: https://developers.notion.com/reference

Endereços, campos e códigos conferidos na documentação e nos tipos do pacote oficial
@notionhq/client 5.35.2, na versão indicada em VERSION."""

import json
import time
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlencode, urlsplit

from django.conf import settings

VERSION = "2026-03-11"
MARKDOWN = "v2"
TIMEOUT = 65  # o Notion pode levar até 60 segundos para responder
MAX_BODY = 12 * 1024**2
MAX_WAIT = 3600
PER_PAGE = 100
PACE = 0.35  # 180 pedidos por minuto nos planos menores


class Failure(Exception):
    """`kind`:
    chave      o token não vale mais ou não serve
    ritmo      limite de uso; tentar depois de `wait` segundos
    negado     a conexão não alcança o que foi pedido, ou ele não existe
    recusado   o pedido não foi aceito, repetir não adianta
    fora       nada foi gravado
    incerto    o pedido saiu, mas não houve confirmação
    O texto pode ser mostrado ao dono."""

    def __init__(self, kind: str, message: str, wait: int = 0):
        super().__init__(message)
        self.kind, self.wait = kind, wait


def exchange(method: str, url: str, headers: dict, data: bytes | None = None):
    """Uma ida ao Notion: código, cabeçalhos e resposta em JSON, ou None se não for JSON."""
    if settings.AI_SIMULATED:  # um token real gravado no modo de teste nunca sai daqui
        from apps.notion import simulated

        return simulated.answer(method, url, headers, data)
    address = urlsplit(url)
    kind = HTTPSConnection if address.scheme == "https" else HTTPConnection
    connection = kind(address.netloc, timeout=TIMEOUT)
    target = f"{address.path}?{address.query}" if address.query else address.path
    try:
        try:
            connection.connect()
        except OSError:
            raise Failure("fora", "Sem conexão com o Notion.") from None
        try:
            connection.request(method, target, data, {"User-Agent": "dephus", **headers})
            response = connection.getresponse()
            content = response.read(MAX_BODY + 1)
        except (OSError, HTTPException):
            raise Failure("incerto", "O Notion não confirmou o pedido.") from None
    finally:
        connection.close()
    try:
        answer = json.loads(content) if len(content) <= MAX_BODY else None
    except ValueError:
        answer = None
    return response.status, {k.lower(): v for k, v in response.getheaders()}, answer


class Client:
    def __init__(self, token: str):
        self._token = token
        self._last = 0.0

    def _call(self, method: str, path: str, body: dict | None = None, **params) -> dict:
        if not settings.AI_SIMULATED:
            time.sleep(max(0.0, self._last + PACE - time.monotonic()))
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Notion-Version": VERSION,
            "Accept": "application/json",
        }
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        url = f"{settings.NOTION_URL}/v1{path}"
        if params:
            url += f"?{urlencode(params)}"
        try:
            return read(*exchange(method, url, headers, data))
        finally:
            self._last = time.monotonic()

    def _pages(self, limit: int, call) -> tuple[list[dict], bool]:
        """Até `limit` páginas de resultados. O segundo valor diz se ficou algo de fora."""
        rows, cursor = [], ""
        for _ in range(limit):
            answer = call(cursor)
            rows += [row for row in answer.get("results") or [] if isinstance(row, dict)]
            cut = (answer.get("request_status") or {}).get("type") == "incomplete"
            cursor = answer.get("next_cursor")
            if not answer.get("has_more") or not cursor:
                return rows, cut
        return rows, True

    def me(self) -> dict:
        return self._call("GET", "/users/me")

    def page(self, key: str) -> dict:
        return self._call("GET", f"/pages/{key}")

    def markdown(self, key: str) -> dict:
        answer = self._call("GET", f"/pages/{key}/markdown", markdown_version=MARKDOWN)
        if not isinstance(answer.get("markdown"), str):
            raise Failure("incerto", "O Notion devolveu uma resposta inesperada.")
        return answer

    def block(self, key: str) -> dict:
        return self._call("GET", f"/blocks/{key}")

    def children(self, key: str, limit: int) -> tuple[list[dict], bool]:
        def call(cursor):
            more = {"start_cursor": cursor} if cursor else {}
            return self._call("GET", f"/blocks/{key}/children", page_size=PER_PAGE, **more)

        return self._pages(limit, call)

    def database(self, key: str) -> dict:
        return self._call("GET", f"/databases/{key}")

    def rows(self, data_source: str, limit: int, since="") -> tuple[list[dict], bool]:
        """As linhas da base, das mudadas por último para as mais antigas."""
        body = {
            "page_size": PER_PAGE,
            "sorts": [{"timestamp": "last_edited_time", "direction": "descending"}],
        }
        if since:
            body["filter"] = {
                "timestamp": "created_time",
                "created_time": {"on_or_after": since},
            }

        def call(cursor):
            more = {"start_cursor": cursor} if cursor else {}
            return self._call("POST", f"/data_sources/{data_source}/query", body | more)

        return self._pages(limit, call)

    def create(self, parent: dict, title: str, markdown: str) -> dict:
        body = {
            "parent": parent,
            "properties": {"title": {"title": [{"text": {"content": title}}]}},
            "markdown": markdown,
            "markdown_version": MARKDOWN,
            "notifications": {"mode": "silent"},
        }
        return self._call("POST", "/pages", body)


def _wait(headers: dict) -> int:
    asked = headers.get("retry-after", "")
    return min(MAX_WAIT, max(1, int(asked))) if asked.isdecimal() else 60


def read(status: int, headers: dict, answer) -> dict:
    if 200 <= status < 300:
        if not isinstance(answer, dict):
            raise Failure("incerto", "O Notion devolveu uma resposta inválida.")
        return answer
    extra = answer.get("additional_data") if isinstance(answer, dict) else None
    reason = extra.get("rate_limit_reason") if isinstance(extra, dict) else ""
    if status == 429 and reason == "public_api_request_blocked":
        raise Failure("chave", "O Notion restringiu o acesso desta conexão.")
    if status in (429, 529):
        raise Failure("ritmo", "O Notion pediu uma pausa nas consultas.", _wait(headers))
    if status == 401:
        raise Failure("chave", "O Notion recusou o token. Ele pode ter sido trocado ou apagado.")
    if status in (403, 404):
        raise Failure(
            "negado",
            "O Notion não dá este acesso à conexão. Confira se a página foi liberada para ela e "
            "as permissões da conexão.",
        )
    if status == 409:  # a gravação foi desfeita por outra que chegou junto
        raise Failure("fora", "O Notion estava ocupado com outra mudança.")
    if status >= 500:
        raise Failure("incerto", "O Notion está com falha.")
    raise Failure("recusado", "O Notion não aceitou o pedido.")
