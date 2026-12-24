"""Cliente do Model Context Protocol por HTTP: https://modelcontextprotocol.io/specification

Fala a versão 2026-07-28, sem sessão, e as anteriores com `initialize`. Só usa ferramentas: não
oferece ao servidor nenhum recurso do Dephus. Conferido na especificação e contra o pacote oficial
em tests/test_mcp_oficial.py."""

import base64
import json
import ssl
import time
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from ipaddress import ip_address
from itertools import count
from socket import SOCK_STREAM, create_connection, getaddrinfo
from urllib.parse import urlsplit

from django.conf import settings

from apps.mcp.content import mirrored

MODERN = "2026-07-28"
LEGACY = ["2025-11-25", "2025-06-18", "2025-03-26"]
ABOUT = {"name": "dephus", "version": "1"}
META = "io.modelcontextprotocol/"
TIMEOUT = 30  # segundos para a resposta inteira
CONNECT = 10
MAX_BODY = 2 * 1024**2
MAX_WAIT = 3600
MAX_PAGES = 10
MAX_TOOLS = 200


class Failure(Exception):
    """`kind`:
    chave      o servidor recusou o acesso
    ritmo      limite de uso, nada foi feito; tentar depois de `wait` segundos
    fora       o pedido não chegou a sair
    versao     a definição ou a versão guardada não serve mais, nada foi feito
    recusado   o servidor não aceitou; repetir não adianta
    incerto    o pedido saiu, mas não se sabe o que aconteceu
    O texto pode ser mostrado ao dono e nunca traz palavras do servidor."""

    def __init__(self, kind: str, message: str, wait: int = 0, supported=()):
        super().__init__(message)
        self.kind, self.wait, self.supported = kind, wait, supported


def _public(address: str) -> bool:
    ip = ip_address(address)
    if ip.version == 6:  # fora desta faixa há túneis e traduções para endereços internos
        return ip.is_global and ip.packed[0] >> 5 == 1 and not (ip.sixtofour or ip.teredo)
    return ip.is_global and not ip.is_multicast


def private_allowed(address) -> bool:
    """`address` é o resultado de urlsplit. A lista só muda no servidor, em `.env`."""
    port = address.port or (443 if address.scheme == "https" else 80)
    return f"{address.hostname}:{port}" in settings.MCP_PRIVATE_HOSTS


def _connect(address) -> HTTPConnection:
    """Confere o endereço e conecta exatamente nele: o nome não é consultado de novo."""
    secure = address.scheme == "https"
    port = address.port or (443 if secure else 80)
    private = private_allowed(address)
    if not secure and not private:
        raise Failure("recusado", "O endereço precisa começar com https.")
    try:
        found = [row[4][0] for row in getaddrinfo(address.hostname, port, type=SOCK_STREAM)]
    except (OSError, UnicodeError):
        raise Failure("fora", "O endereço do servidor não foi encontrado.") from None
    if not private and not all(map(_public, found)):
        raise Failure("recusado", "O endereço leva a uma rede interna.")
    connection = (HTTPSConnection if secure else HTTPConnection)(address.hostname, port)
    plain = None
    for target in found[:3]:
        try:
            plain = create_connection((target, port), timeout=CONNECT)
            if secure:
                context = ssl.create_default_context()
                plain = context.wrap_socket(plain, server_hostname=address.hostname)
        except ssl.SSLError:
            raise Failure("recusado", "O certificado do servidor não é válido.") from None
        except OSError:
            continue
        connection.sock = plain
        return connection
    raise Failure("fora", "Sem conexão com o servidor.")


def _events(chunks):
    """As mensagens JSON de um fluxo de eventos (SSE)."""
    pending, data = b"", []
    for chunk in chunks:
        pending += chunk
        *lines, pending = pending.replace(b"\r\n", b"\n").split(b"\n")
        for line in lines:
            if line.startswith(b"data:"):
                data.append(line[5:].removeprefix(b" "))
            elif not line and data:
                yield b"\n".join(data)
                data = []


def _parsed(raw: bytes):
    try:
        found = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None


def _read(response, sock, wanted, deadline) -> dict | None:
    """A resposta ao pedido `wanted`. O resto do fluxo não interessa."""

    def chunks():
        size = 0
        # Lida por inteiro, a resposta fecha a conexão, e mexer no prazo dela já seria um erro.
        while not response.isclosed():
            if (left := deadline - time.monotonic()) <= 0:
                raise TimeoutError
            sock.settimeout(left)
            chunk = response.read1(65536)
            if not chunk:
                return
            size += len(chunk)
            if size > MAX_BODY:
                raise Failure("incerto", "A resposta do servidor é grande demais.")
            yield chunk

    if response.headers.get_content_type() == "text/event-stream":
        for raw in _events(chunks()):
            message = _parsed(raw)
            if message and message.get("id") == wanted and message.keys() & {"result", "error"}:
                return message
        return None
    return _parsed(b"".join(chunks()))


def exchange(method: str, url: str, headers: dict, data: bytes | None, wanted=None):
    """Uma ida ao servidor: código, cabeçalhos e a mensagem JSON-RPC, se houver."""
    if settings.AI_SIMULATED:  # no modo de teste, nenhum servidor real é chamado
        from apps.mcp import simulated

        return simulated.answer(method, url, headers, data)
    address = urlsplit(url)
    connection = _connect(address)
    sock, deadline = connection.sock, time.monotonic() + TIMEOUT
    target = f"{address.path or '/'}?{address.query}" if address.query else address.path or "/"
    try:
        sock.settimeout(TIMEOUT)
        connection.request(method, target, data, {"User-Agent": "dephus", **headers})
        response = connection.getresponse()
        message = _read(response, sock, wanted, deadline)
        return response.status, {k.lower(): v for k, v in response.getheaders()}, message
    except (OSError, HTTPException):
        raise Failure("incerto", "O servidor não confirmou o pedido.") from None
    finally:
        connection.close()
        sock.close()


def _header(value) -> str:
    text = {True: "true", False: "false"}[value] if isinstance(value, bool) else str(value)
    plain = all(" " <= char <= "~" for char in text) and text == text.strip()
    if plain and not (text.startswith("=?base64?") and text.endswith("?=")):
        return text
    return f"=?base64?{base64.b64encode(text.encode()).decode()}?="


def _mirror(schema: dict, arguments: dict) -> dict:
    headers = {}
    for name, path in mirrored(schema).values():
        value = arguments
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, (str, int)):
            headers[f"Mcp-Param-{name}"] = _header(value)
    return headers


def _wait(headers: dict) -> int:
    asked = headers.get("retry-after", "")
    return min(MAX_WAIT, max(1, int(asked))) if asked.isdecimal() else 60


def _outcome(status: int, headers: dict, message: dict | None) -> dict:
    error = message.get("error") if message else None
    if isinstance(error, dict):
        extra = error.get("data") if isinstance(error.get("data"), dict) else {}
        listed = extra.get("supported")
        if error.get("code") == -32022:
            raise Failure(
                "versao",
                "O servidor usa outra versão do protocolo.",
                supported=listed if isinstance(listed, list) else (),
            )
        if error.get("code") == -32020:
            raise Failure("versao", "O servidor mudou o que espera desta ferramenta.")
    if status == 401:
        if "resource_metadata" in headers.get("www-authenticate", ""):
            raise Failure(
                "chave",
                "O servidor recusou o acesso e pede login por OAuth, que o Dephus ainda não faz. "
                "Veja se ele também aceita um token fixo.",
            )
        raise Failure("chave", "O servidor recusou o acesso. Confira o token.")
    if status == 403:
        raise Failure("recusado", "O servidor não permite isto para este token.")
    if status == 429:
        raise Failure("ritmo", "O servidor pediu uma pausa.", _wait(headers))
    if 300 <= status < 400:
        raise Failure("recusado", "O servidor manda para outro endereço. Use o endereço final.")
    if status >= 500:
        raise Failure("incerto", "O servidor está com falha.")
    if error or status >= 400:
        raise Failure("recusado", "O servidor não aceitou o pedido.")
    found = message.get("result") if message else None
    if not isinstance(found, dict):
        raise Failure("incerto", "O servidor devolveu uma resposta inesperada.")
    match found.get("resultType", "complete"):
        case "complete":
            return found
        case "input_required":
            raise Failure(
                "recusado",
                "O servidor pediu mais informações no meio do uso. O Dephus não faz isso.",
            )
    raise Failure("incerto", "O servidor devolveu um tipo de resposta desconhecido.")


class Client:
    """Use com `with`: nas versões antigas há uma sessão a encerrar."""

    def __init__(self, url: str, token: str, version: str = ""):
        self._url, self._token, self.version = url, token, version
        self._session, self._open, self._ids = "", False, count(1)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self._session:
            try:
                exchange("DELETE", self._url, self._headers(), None)
            except Failure:
                pass  # a sessão vence sozinha no servidor

    def _headers(self) -> dict:
        headers = {"Accept": "application/json, text/event-stream"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        if self.version:
            headers["MCP-Protocol-Version"] = self.version
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        return headers

    def _post(self, method: str, params: dict, headers=None, notice=False):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notice:
            body["id"] = next(self._ids)
        headers = {**self._headers(), "Content-Type": "application/json", **(headers or {})}
        return exchange("POST", self._url, headers, json.dumps(body).encode(), body.get("id"))

    def _request(self, method: str, params: dict, headers=None) -> dict:
        if self.version == MODERN:
            params = params | {
                "_meta": {
                    f"{META}protocolVersion": MODERN,
                    f"{META}clientInfo": ABOUT,
                    f"{META}clientCapabilities": {},
                }
            }
            headers = {"Mcp-Method": method, **(headers or {})}
        else:
            headers = None
            self._start()
        return _outcome(*self._post(method, params, headers))

    def _start(self) -> None:
        """Apresentação exigida até a versão 2025-11-25. Nada foi pedido ainda, então uma falha
        aqui nunca deixa dúvida."""
        if self._open:
            return
        self.version = ""
        params = {"protocolVersion": LEGACY[0], "capabilities": {}, "clientInfo": ABOUT}
        try:
            status, headers, message = self._post("initialize", params)
            version = _outcome(status, headers, message).get("protocolVersion")
            if version not in LEGACY:
                raise Failure("recusado", "O servidor usa uma versão do protocolo não suportada.")
            self.version = version
            session = headers.get("mcp-session-id", "")
            if len(session) <= 1000 and all("!" <= char <= "~" for char in session):
                self._session = session
            self._post("notifications/initialized", {}, notice=True)
        except Failure as exc:
            if exc.kind == "incerto":
                raise Failure("fora", str(exc)) from None
            raise
        self._open = True

    def discover(self) -> None:
        """Descobre a versão, que passa a valer em `version`."""
        self.version = MODERN
        try:
            supported = self._request("server/discover", {}).get("supportedVersions")
        except Failure as exc:
            if exc.kind in ("chave", "fora", "ritmo"):
                raise
            supported = exc.supported  # vazio quando o servidor é de antes desta consulta
        supported = supported if isinstance(supported, (list, tuple)) else ()
        if MODERN in supported:
            return
        if supported and not set(LEGACY) & {v for v in supported if isinstance(v, str)}:
            raise Failure("recusado", "O servidor usa uma versão do protocolo não suportada.")
        self._start()

    def tools(self) -> tuple[list, bool]:
        """As ferramentas anunciadas e se alguma ficou de fora."""
        found, params = [], {}
        for _ in range(MAX_PAGES):
            answer = self._request("tools/list", params)
            rows = answer.get("tools")
            found += rows if isinstance(rows, list) else []
            if len(found) > MAX_TOOLS:
                break
            if answer.get("nextCursor") is None:
                return found, False
            params = {"cursor": answer["nextCursor"]}
        return found[:MAX_TOOLS], True

    def call(self, name: str, arguments: dict, schema: dict) -> dict:
        headers = {"Mcp-Name": _header(name), **_mirror(schema, arguments)}
        return self._request("tools/call", {"name": name, "arguments": arguments}, headers)
