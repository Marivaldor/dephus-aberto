"""Notion fictício para desenvolvimento e testes, guardado no cache. Não usa rede.

Responde nos mesmos endereços, com o mesmo formato e os mesmos códigos usados pelo cliente. O
comando `notion_simulado` muda o que ele contém e provoca falhas."""

import json
import re
from datetime import timedelta
from urllib.parse import parse_qsl, urlsplit

from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.notion.client import MARKDOWN, VERSION, Failure
from apps.notion.content import key as clean_key

KEY = "notion:simulado"
TTL = 7 * 86400
TOKEN = "ntn_" + "ficticio" * 4
PERSONAL = "ntn_" + "pessoal" * 5
HOME = f"{1:032x}"
TASKS = f"{2:032x}"
OTHER = f"{3:032x}"


def link(key: str, title="Pagina") -> str:
    return f"https://www.notion.so/{title.replace(' ', '-')}-{key}"


def _dashed(key: str) -> str:
    return "-".join((key[:8], key[8:12], key[12:16], key[16:20], key[20:]))


def _stamp(moment) -> str:
    """O Notion arredonda ao minuto."""
    return f"{moment:%Y-%m-%dT%H:%M}:00.000Z"


def _initial() -> dict:
    state = {"next": 100, "faults": [], "writes": 0, "hidden": [], "nodes": {}, "blocks": {}}
    _put(state, "page", "Casa", "", HOME, "Tudo sobre a casa.")
    _put(
        state,
        "page",
        "Reforma da cozinha",
        HOME,
        body="## Orçamento\n\nO marceneiro cobrou **4.200 reais**, com entrega em março.\n\n"
        "![Foto](https://arquivos.exemplo/foto.png?assinatura=segredo)",
    )
    _put(state, "database", "Tarefas da casa", HOME, TASKS)
    _put(state, "page", "Trocar o filtro", TASKS, props={"Situação": _status("A fazer")})
    _put(state, "page", "Pintar o portão", TASKS, props={"Situação": _status("Feito")})
    _put(state, "page", "Projeto Horta", "", OTHER, "Irrigação por gotejamento.")
    return state


def _status(name: str) -> dict:
    return {"id": "abc", "type": "status", "status": {"name": name}}


def _put(state, kind, title, parent="", key="", body="", props=None, minutes_ago=60) -> dict:
    state["next"] += 1
    key = key or f"{state['next']:032x}"
    moment = _stamp(timezone.now() - timedelta(minutes=minutes_ago))
    state["nodes"][key] = {
        "kind": kind,
        "title": title,
        "parent": parent,
        "body": body,
        "props": props or {},
        "created": moment,
        "edited": moment,
        "trash": False,
        "block": "",  # quando está dentro de um bloco, e não direto na página
    }
    return {"key": key, **state["nodes"][key]}


def _source(key: str) -> str:
    """O código da fonte de dados é diferente do código da base."""
    return f"d{key[1:]}"


def load() -> dict:
    return cache.get(KEY) or _initial()


def save(state: dict) -> None:
    cache.set(KEY, state, TTL)


def reset() -> None:
    cache.delete(KEY)


def _error(status: int, code: str, headers=None, **extra):
    return status, headers or {}, {"object": "error", "status": status, "code": code, **extra}


def answer(method: str, url: str, headers: dict, data: bytes | None):
    state, address = load(), urlsplit(url)
    path = address.path.removeprefix("/v1")
    write = method == "POST" and path == "/pages"
    place = "ESCRITA" if write else "LEITURA"
    fault = next((f for f in state["faults"] if f["place"] == place), None)
    if fault:
        state["faults"].remove(fault)
        save(state)
        match fault["kind"]:
            case "fora":
                raise Failure("fora", "Sem conexão com o Notion.")
            case "ritmo":
                return _error(429, "rate_limited", {"retry-after": "2"})
            case "chave":
                return _error(401, "unauthorized")
            case "ocupado":
                return _error(409, "conflict_error")
            case "negado":
                return _error(403, "restricted_resource")
            case "perdido":  # não chegou, e quem enviou não sabe
                raise Failure("incerto", "O Notion não confirmou o pedido.")
    if headers.get("Notion-Version") != VERSION:
        return _error(400, "missing_version")
    token = headers["Authorization"].removeprefix("Bearer ")
    if "ficticio" not in token and "pessoal" not in token:
        return _error(401, "unauthorized")
    body = json.loads(data) if data else {}
    result = _route(state, method, path, dict(parse_qsl(address.query)), body, token)
    save(state)
    if fault:  # "incerto": chegou, mas a confirmação se perdeu
        raise Failure("incerto", "O Notion não confirmou o pedido.")
    return result


def _visible(state, key: str) -> dict | None:
    node, place = state["nodes"].get(key), key
    while place:
        if place in state["hidden"]:
            return None
        place = state["nodes"].get(place, {}).get("parent", "")
    return node


def _route(state, method, path, params, body, token):
    if path == "/users/me":
        owner = {"type": "user"} if "pessoal" in token else {"type": "workspace", "workspace": True}
        bot = {"owner": owner, "workspace_name": "Espaço fictício"}
        return 200, {}, {"object": "user", "type": "bot", "bot": bot}
    if path == "/pages" and method == "POST":
        return _create(state, body)
    match = re.fullmatch(r"/(pages|databases|data_sources|blocks)/([0-9a-f-]+)(/\w+)?", path)
    if not match:
        return _error(400, "invalid_request_url")
    place, key, rest = match[1], clean_key(match[2]), match[3] or ""
    if place == "data_sources":
        bases = [k for k, n in state["nodes"].items() if n["kind"] == "database"]
        key = next((k for k in bases if _source(k) == key), "")
    if place == "blocks" and key in state["blocks"]:
        parent = {"type": "page_id", "page_id": _dashed(state["blocks"][key])}
        return 200, {}, {"object": "block", "id": _dashed(key), "parent": parent}
    node = _visible(state, key)
    if node is None or (place, node["kind"]) in (("pages", "database"), ("databases", "page")):
        return _error(404, "object_not_found")
    if place == "data_sources":
        return _rows(state, key, body)
    if place == "blocks":
        return _blocks(state, key, params)
    if rest == "/markdown":
        if params.get("markdown_version") != MARKDOWN:
            return _error(400, "validation_error")
        return 200, {}, _markdown(state, key, node)
    return 200, {}, _object(state, key, node)


def _parent(state, node) -> dict:
    if not node["parent"]:
        return {"type": "workspace", "workspace": True}
    if node["block"]:
        return {"type": "block_id", "block_id": _dashed(node["block"])}
    above = state["nodes"][node["parent"]]
    if above["kind"] == "database":
        ids = {"data_source_id": _source(node["parent"]), "database_id": _dashed(node["parent"])}
        return {"type": "data_source_id", **ids}
    return {"type": "page_id", "page_id": _dashed(node["parent"])}


def _object(state, key, node) -> dict:
    text = [{"type": "text", "plain_text": node["title"]}]
    common = {
        "object": node["kind"],
        "id": _dashed(key),
        "created_time": node["created"],
        "last_edited_time": node["edited"],
        "in_trash": node["trash"],
        "url": link(key, node["title"]),
        "parent": _parent(state, node),
    }
    if node["kind"] == "database":
        sources = [{"id": _dashed(_source(key)), "name": node["title"]}]
        return {**common, "title": text, "data_sources": sources}
    name = {"id": "title", "type": "title", "title": text}
    return {**common, "properties": {"Nome": name, **node["props"]}}


def _inside(state, key) -> list[tuple[str, dict]]:
    return [(k, n) for k, n in state["nodes"].items() if n["parent"] == key and not n["trash"]]


def _markdown(state, key, node) -> dict:
    tags = []
    for child, inner in _inside(state, key):
        address = link(child, inner["title"])
        more = f' data-source-url="collection://{_dashed(_source(child))}" inline="false"'
        kind, extra = inner["kind"], more if inner["kind"] == "database" else ""
        tags.append(f'<{kind} url="{address}"{extra}>{inner["title"]}</{kind}>')
    text = "\n\n".join(filter(None, [node["body"], *tags]))
    return {
        "object": "page_markdown",
        "id": _dashed(key),
        "markdown": text,
        "truncated": False,
        "unknown_block_ids": [],
    }


def _listing(rows, size, cursor):
    first = int(cursor or 0)
    more = first + size < len(rows)
    page = {"object": "list", "results": rows[first:][:size], "has_more": more}
    return 200, {}, {**page, "next_cursor": str(first + size) if more else None}


def _rows(state, key, body):
    rows = [_object(state, k, n) for k, n in _inside(state, key)]
    if "filter" in body:
        since = parse_datetime(body["filter"]["created_time"]["on_or_after"])
        rows = [r for r in rows if parse_datetime(r["created_time"]) >= since]
    rows.sort(key=lambda r: r["last_edited_time"], reverse=True)
    return _listing(rows, body["page_size"], body.get("start_cursor"))


def _blocks(state, key, params):
    rows = []
    for child, node in _inside(state, key):
        kind = f"child_{node['kind']}"
        row = {"object": "block", "id": _dashed(child), "type": kind}
        rows.append({**row, "created_time": node["created"], kind: {"title": node["title"]}})
    return _listing(rows, int(params["page_size"]), params.get("start_cursor"))


def _create(state, body):
    parent = body["parent"]
    if "data_source_id" in parent:
        wanted = clean_key(parent["data_source_id"])
        key = next((k for k in state["nodes"] if _source(k) == wanted), "")
    else:
        key = clean_key(parent["page_id"])
    if _visible(state, key) is None:
        return _error(404, "object_not_found")
    state["writes"] += 1
    title = body["properties"]["title"]["title"][0]["text"]["content"]
    new = _put(state, "page", title, key, body=body["markdown"], minutes_ago=0)
    state["nodes"][key]["edited"] = _stamp(timezone.now())
    return 200, {}, _object(state, new["key"], state["nodes"][new["key"]])


# O que acontece do lado de fora.


def add(title: str, body="", parent=HOME, kind="page", **fields) -> str:
    state = load()
    key = _put(state, kind, title, parent, body=body)["key"]
    state["nodes"][key] |= fields
    if parent:
        state["nodes"][parent]["edited"] = _stamp(timezone.now())
    save(state)
    return key


def find(title: str) -> str:
    return next(k for k, n in load()["nodes"].items() if n["title"] == title)


def change(key: str, **fields) -> None:
    state = load()
    state["nodes"][key] |= {"edited": _stamp(timezone.now()), **fields}
    save(state)


def nest(key: str) -> None:
    """Põe a página dentro de um bloco da página em que ela está."""
    state = load()
    block = f"b{key[1:]}"
    state["blocks"][block] = state["nodes"][key]["parent"]
    state["nodes"][key]["block"] = block
    save(state)


def trash(key: str) -> None:
    state = load()
    state["nodes"][key] |= {"trash": True, "edited": _stamp(timezone.now())}
    save(state)


def share(key: str, allowed: bool) -> None:
    state = load()
    state["hidden"] = [k for k in state["hidden"] if k != key] + ([] if allowed else [key])
    save(state)


def fail(kind: str, place="LEITURA") -> None:
    """A próxima chamada de leitura ou de escrita falha."""
    state = load()
    state["faults"].append({"kind": kind, "place": place})
    save(state)
