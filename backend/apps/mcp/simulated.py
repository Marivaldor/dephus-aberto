"""Servidores MCP fictícios para desenvolvimento e testes, guardados no cache. Não usam rede.

Um fala a versão atual do protocolo, o outro só as antigas, com `initialize` e sessão. O comando
`mcp_simulado` muda as ferramentas e provoca falhas."""

import json

from django.core.cache import cache

from apps.mcp.client import LEGACY, MODERN, Failure

KEY = "mcp:simulado"
TTL = 7 * 86400
TOKEN = "token-ficticio-mcp"  # noqa: S105
URL = "https://estoque.exemplo/mcp"
OLD_URL = "https://antigo.exemplo/mcp"
SESSION = "sessao-ficticia"


def _tool(name, title, description, properties, required=(), **notes) -> dict:
    return {
        "name": name,
        "title": title,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": list(required),
        },
        "annotations": notes,
    }


def _initial() -> dict:
    text = {"type": "string"}
    return {
        "faults": [],
        "orders": [],
        "calls": [],
        "stock": {"cabo": 12, "mouse": 3},
        "tools": [
            _tool(
                "consultar_estoque",
                "Consultar estoque",
                "Informa a quantidade de um produto fictício.",
                {"produto": text | {"description": "Nome do produto"}},
                ["produto"],
                readOnlyHint=True,
            ),
            _tool(
                "registrar_pedido",
                "Registrar pedido",
                "Registra um pedido de compra fictício.",
                {
                    "produto": text | {"x-mcp-header": "Produto"},
                    "quantidade": {"type": "integer"},
                },
                ["produto", "quantidade"],
                readOnlyHint=False,
            ),
        ],
    }


def load() -> dict:
    return cache.get(KEY) or _initial()


def save(state: dict) -> None:
    cache.set(KEY, state, TTL)


def reset() -> None:
    cache.delete(KEY)


def fail(kind: str, method: str = "tools/call") -> None:
    state = load()
    state["faults"].append({"kind": kind, "method": method})
    save(state)


def change(tool: str, **fields) -> None:
    state = load()
    next(t for t in state["tools"] if t["name"] == tool).update(fields)
    save(state)


def _error(code: int, status=400, **data):
    return status, {}, {"jsonrpc": "2.0", "error": {"code": code, "message": "x", "data": data}}


def _fault(state, method):
    """Falha pedida, ou None. "incerto" responde depois de fazer; "perdido", sem fazer."""
    fault = next((f for f in state["faults"] if f["method"] == method), None)
    if fault is None:
        return None
    state["faults"].remove(fault)
    save(state)
    match fault["kind"]:
        case "fora":
            raise Failure("fora", "Sem conexão com o servidor.")
        case "perdido":
            raise Failure("incerto", "O servidor não confirmou o pedido.")
        case "ritmo":
            return 429, {"retry-after": "2"}, None
        case "chave":
            return 401, {}, None
        case "versao":
            return _error(-32022, supported=[MODERN])
    return fault["kind"]


def _use(state, params: dict) -> dict:
    arguments = params.get("arguments") or {}
    state["calls"].append({"name": params.get("name"), "arguments": arguments})
    match params.get("name"):
        case "consultar_estoque":
            product = str(arguments.get("produto", ""))
            amount = state["stock"].get(product.lower())
            if amount is None:
                text, bad = f"Produto {product} não encontrado.", True
            else:
                text, bad = f"{product}: {amount} unidades.", False
        case "registrar_pedido":
            state["orders"].append(arguments)
            text, bad = f"Pedido {len(state['orders'])} registrado.", False
        case _:
            text, bad = "Feito.", False
    return {"content": [{"type": "text", "text": text}], "isError": bad}


def answer(method: str, url: str, headers: dict, data: bytes | None):
    if url not in (URL, OLD_URL):
        raise Failure("fora", "O endereço do servidor não foi encontrado.")
    if headers.get("Authorization") != f"Bearer {TOKEN}":
        return 401, {}, None
    if method == "DELETE":
        return 200, {}, None
    message = json.loads(data)
    name, params, state = message["method"], message["params"], load()
    fault = _fault(state, name)
    if isinstance(fault, tuple):
        return fault
    extra = {}
    if url == OLD_URL:
        if name == "initialize":
            extra = {"mcp-session-id": SESSION}
            result = {"protocolVersion": LEGACY[1], "capabilities": {"tools": {}}}
            return 200, extra, {"jsonrpc": "2.0", "id": message["id"], "result": result}
        if headers.get("Mcp-Session-Id") != SESSION or "_meta" in params:
            return 400, {}, None
        if name == "notifications/initialized":
            return 202, {}, None
    else:
        version = (params.get("_meta") or {}).get("io.modelcontextprotocol/protocolVersion")
        if version != MODERN or headers.get("MCP-Protocol-Version") != MODERN:
            return _error(-32022, supported=[MODERN])
        if headers.get("Mcp-Method") != name:
            return _error(-32020)
        extra = {"resultType": "complete"}
    match name:
        case "server/discover":
            result = {"supportedVersions": [MODERN], "capabilities": {"tools": {}}}
        case "tools/list":
            result = {"tools": state["tools"]}
        case "tools/call":
            if url == URL and headers.get("Mcp-Name") != params["name"]:
                return _error(-32020)
            result = _use(state, params)
            save(state)
        case _:
            return _error(-32601, 404)
    if fault == "incerto":
        raise Failure("incerto", "O servidor não confirmou o pedido.")
    return 200, {}, {"jsonrpc": "2.0", "id": message["id"], "result": result | extra}
