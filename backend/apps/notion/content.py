"""O texto das páginas. O Notion entrega Markdown com marcas próprias, em forma de etiquetas:
https://developers.notion.com/guides/data-apis/notion-flavored-markdown"""

import html
import re
from dataclasses import dataclass

CODE = re.compile(
    r"(?:^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n.*?(?:^[ \t]*(?P=fence)[`~]*[ \t]*$|\Z)"
    r"|(?P<tick>`+)(?!`)[^\n]+?(?<!`)(?P=tick)(?!`))",
    re.S | re.M,
)
CHILD = re.compile(r"(?<!\\)<(page|database)\b([^<>]*)>")
URL = re.compile(r'(?<![\w-])url="([^"]*)"')
TAG = re.compile(r"(?<!\\)</?[a-z][a-z0-9-]*(?:\s[^<>]*)?/?>")
MEDIA = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
DATE = re.compile(r'(?<!\\)<date\b[^<>]*?start="([^"]*)"[^<>]*>')
ID = re.compile(r"[0-9a-f]{32}$")
PROPERTY = 1000


@dataclass
class Child:
    kind: str  # "page" ou "database"
    key: str


def key(value) -> str:
    """Código de 32 caracteres, a partir de um endereço ou de um código com ou sem traços."""
    text = str(value or "").split("?")[0].split("#")[0].rstrip("/").replace("-", "").lower()
    found = ID.search(text)
    return found[0] if found else ""


def _split(markdown: str) -> list[tuple[str, bool]]:
    """Pedaços do texto e se cada um é código. Dentro de código, etiqueta é só texto."""
    parts, place = [], 0
    for found in CODE.finditer(markdown):
        parts += [(markdown[place : found.start()], False), (found[0], True)]
        place = found.end()
    return [*parts, (markdown[place:], False)]


def children(markdown: str) -> list[Child]:
    found = {}
    for text, is_code in _split(markdown):
        for kind, attributes in [] if is_code else CHILD.findall(text):
            address = URL.search(attributes)
            if address and (code := key(html.unescape(address[1]))):
                found.setdefault(code, Child(kind, code))
    return list(found.values())


def _plain(text: str) -> str:
    text = MEDIA.sub(r"\1", text)  # os endereços de imagens e arquivos dão acesso a eles
    text = DATE.sub(r"\1", text)
    text = re.sub(r"</t[dh]>\s*(?=<t[dh])", " | ", text)
    text = re.sub(r"<br ?/?>|</tr>|</li>", "\n", text)
    text = TAG.sub("", text)
    return html.unescape(re.sub(r"\\([<>|*_~`\[\]#$\\])", r"\1", text))


def clean(markdown: str) -> str:
    """O que uma pessoa leria: sem etiquetas e sem endereços de arquivos."""
    parts = [text if is_code else _plain(text) for text, is_code in _split(markdown)]
    return re.sub(r"\n{3,}", "\n\n", "".join(parts).replace("\0", "")).strip()


def harmless(markdown: str) -> str:
    """Texto para enviar. Etiqueta vira texto, e imagem vira link: o Notion não busca nada fora,
    não menciona ninguém e não esconde conteúdo do que o dono leu ao aprovar."""
    return "".join(
        text if is_code else re.sub(r"(?<!\\)<(?=[a-zA-Z/!])", r"\\<", text).replace("![", "[")
        for text, is_code in _split(markdown)
    )


def rich(parts) -> str:
    texts = [str(p.get("plain_text") or "") for p in parts or [] if isinstance(p, dict)]
    return " ".join("".join(texts).replace("\0", "").split())


def title(page: dict) -> str:
    for value in (page.get("properties") or {}).values():
        if value.get("type") == "title":
            return rich(value.get("title"))[:200]
    return ""


def _value(field: dict) -> str:
    """Pessoas, e-mails, telefones, arquivos e relações ficam de fora."""
    kind = field.get("type")
    value = field.get(kind)
    if value is None or value == "" or value == []:
        return ""
    match kind:
        case "rich_text":
            return rich(value)
        case "number" | "url":
            return str(value)
        case "checkbox":
            return "sim" if value else "não"
        case "select" | "status":
            return str(value.get("name") or "")
        case "multi_select":
            return ", ".join(str(option.get("name") or "") for option in value)
        case "date":
            return " até ".join(str(value[k]) for k in ("start", "end") if value.get(k))
        case "formula" if value.get("type") in ("string", "number"):
            return str(value.get(value["type"]) or "")
    return ""


def properties(page: dict) -> str:
    lines = []
    for name, field in (page.get("properties") or {}).items():
        if value := _value(field)[:PROPERTY]:
            lines.append(f"{' '.join(str(name).split())}: {value}")
    return "\n".join(lines)
