"""O que vem de um servidor: definições de ferramentas e resultados. Tudo é texto de terceiros."""

import hashlib
import json
import re
import unicodedata

MAX_DESCRIPTION = 4_000
MAX_SCHEMA = 12_000
MAX_DEPTH = 12
MAX_RESULT = 20_000
NAME = re.compile(r"[A-Za-z0-9_.-]{1,128}")
HEADER = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
HIDDEN = {"Cc", "Cf", "Cn", "Co", "Cs"}


def _shown(char: str) -> bool:
    if char in "\n\t":
        return True
    # Seletores de variação não aparecem na tela e podem carregar texto escondido.
    if 0xFE00 <= ord(char) <= 0xFE0F or 0xE0100 <= ord(char) <= 0xE01EF:
        return False
    return unicodedata.category(char) not in HIDDEN


def visible(value) -> str:
    """Só o que o dono consegue ver na tela chega ao modelo."""
    return "".join(filter(_shown, value)) if isinstance(value, str) else ""


def _strings(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _strings(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _strings(inner)
    elif isinstance(value, str):
        yield value


def _depth(value) -> int:
    inner = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return 1 + max(map(_depth, inner), default=0)


def _references(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in ("$ref", "$dynamicRef", "$recursiveRef"):
                yield inner
            yield from _references(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _references(inner)


def _marks(value) -> int:
    """Quantas vezes `x-mcp-header` aparece, em qualquer lugar."""
    if isinstance(value, dict):
        return ("x-mcp-header" in value) + sum(map(_marks, value.values()))
    return sum(map(_marks, value)) if isinstance(value, list) else 0


def mirrored(schema: dict, path=()) -> dict[str, tuple]:
    """Parâmetros que o servidor pede também em cabeçalhos: nome e caminho até o valor.

    ValueError se a marcação não segue a especificação, que manda recusar a ferramenta."""
    found = {}
    properties = schema.get("properties")
    for key, inner in properties.items() if isinstance(properties, dict) else ():
        if not isinstance(inner, dict):
            continue
        if "x-mcp-header" in inner:
            name = inner["x-mcp-header"]
            if not isinstance(name, str) or not HEADER.fullmatch(name):
                raise ValueError
            if inner.get("type") not in ("string", "integer", "boolean"):
                raise ValueError
            found[name.lower()] = (name, (*path, key))
        deeper = mirrored(inner, (*path, key))
        if found.keys() & deeper.keys():
            raise ValueError
        found |= deeper
    if not path and _marks(schema) != len(found):  # há marca repetida ou em lugar proibido
        raise ValueError
    return found


def _schema_problem(schema) -> str:
    if not isinstance(schema, dict) or schema.get("type") != "object":
        return "Os parâmetros não estão no formato esperado."
    if len(json.dumps(schema, ensure_ascii=False)) > MAX_SCHEMA or _depth(schema) > MAX_DEPTH:
        return "Os parâmetros são grandes demais."
    if any(visible(text) != text.replace("\r", "") for text in _strings(schema)):
        return "Os parâmetros trazem caracteres invisíveis."
    if any(not isinstance(ref, str) or not ref.startswith("#") for ref in _references(schema)):
        return "Os parâmetros dependem de um endereço externo."
    try:
        mirrored(schema)
    except ValueError:
        return "Os parâmetros pedem cabeçalhos inválidos."
    return ""


def review(tool) -> dict | None:
    """Os campos de `ServerTool`, ou None se nem o nome serve."""
    if not isinstance(tool, dict) or not NAME.fullmatch(str(tool.get("name") or "")):
        return None
    notes = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
    description = visible(tool.get("description")).strip()
    schema = tool.get("inputSchema")
    try:
        problem = _schema_problem(schema)
    except RecursionError:
        problem = "Os parâmetros são grandes demais."
    if len(description) > MAX_DESCRIPTION:
        problem = problem or "A descrição é grande demais para ser conferida."
    if problem:
        schema = {}
    fields = {
        "name": tool["name"],
        "title": " ".join(visible(tool.get("title") or notes.get("title")).split())[:200],
        "description": description[:MAX_DESCRIPTION],
        "schema": schema,
        "read_only": notes.get("readOnlyHint") is True and notes.get("destructiveHint") is not True,
    }
    mark = json.dumps(fields, sort_keys=True, ensure_ascii=False)
    fields["fingerprint"] = hashlib.sha256(mark.encode()).hexdigest()
    return fields | {"problem": problem}


def explained(description: str, schema: dict) -> str:
    """O texto que o dono lê antes de liberar, e com o qual compara uma mudança."""
    return f"{description}\n\n{json.dumps(schema, ensure_ascii=False, indent=2)}".strip()


def result(answer: dict) -> tuple[str, bool]:
    """O texto do resultado e se o servidor o marcou como erro."""
    parts = []
    items = answer.get("content")
    for item in items if isinstance(items, list) else ():
        if not isinstance(item, dict):
            continue
        inner = item.get("resource") if isinstance(item.get("resource"), dict) else {}
        match item.get("type"):
            case "text":
                parts.append(visible(item.get("text")))
            case "resource" if isinstance(inner.get("text"), str):
                parts.append(visible(inner["text"]))
            case "resource_link":
                label = visible(item.get("name")) or "sem nome"
                parts.append(f"[link não aberto: {label}, {visible(item.get('uri'))}]")
            case _:
                parts.append("[conteúdo que não é texto, não lido]")
    if not any(parts) and answer.get("structuredContent") is not None:
        parts = [visible(json.dumps(answer["structuredContent"], ensure_ascii=False, indent=1))]
    text = "\n".join(filter(None, parts)).strip()
    if len(text) > MAX_RESULT:
        text = text[:MAX_RESULT] + "\n(resultado cortado: era maior que o limite)"
    return text or "O servidor respondeu sem texto.", answer.get("isError") is True
