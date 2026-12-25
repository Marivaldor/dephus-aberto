"""O que pode ser lido de um projeto de código. Vale para toda leitura, venha de onde vier: arquivo
com cara de segredo nunca é aberto, texto com cara de chave nunca segue adiante, e o valor de uma
senha escrita no código é trocado por um marcador antes de ir à IA."""

import re
import zlib
from dataclasses import dataclass, field

MAX_FILE = 200_000

IGNORED = {
    ".git", ".hg", ".idea", ".mypy_cache", ".next", ".pytest_cache", ".ruff_cache", ".tox",
    ".venv", "__pycache__", "build", "dist", "node_modules", "target", "vendor", "venv",
}  # fmt: skip
SECRET_NAME = re.compile(
    r"(?i)(^\.env(?!\.(example|exemplo|sample|template)$)|\.(pem|key|p12|pfx|jks|kdbx|keystore)$"
    r"|^id_(rsa|dsa|ecdsa|ed25519)|^\.(npmrc|pypirc|netrc|pgpass|htpasswd)$"
    r"|^(credentials?|secrets?)(\.|$))"
)
SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bgh[pousr]_[A-Za-z0-9]{30,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{30,}"
    r"|\bAKIA[A-Z0-9]{16}\b|\bsk-[A-Za-z0-9_-]{24,}|\bxox[abprs]-[A-Za-z0-9-]{20,}"
    r"|\bAIza[A-Za-z0-9_-]{35}"
)


def safe(path: str) -> bool:
    parts = path.split("/")
    odd = re.search(r"[\x00-\x1f\x7f\\:]", path)
    return not odd and len(path) <= 300 and not {"", ".", ".."} & set(parts)


def blocked(path: str) -> str:
    """Por que o arquivo não entra na cópia, decidido só pelo nome."""
    if not safe(path):
        return "caminho inválido"
    return "pode conter segredo" if SECRET_NAME.search(path.rpartition("/")[2]) else ""


def ignored(path: str) -> bool:
    return bool(IGNORED & set(path.split("/")[:-1]))


def as_text(data: bytes) -> tuple[str, str]:
    """O texto do arquivo, ou o motivo para não o usar."""
    if len(data) > MAX_FILE:
        return "", "grande demais"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return "", "não é texto"
    if "\0" in text:
        return "", "não é texto"
    if SECRET_TEXT.search(text):
        return "", "contém algo parecido com uma chave ou senha"
    return text, ""


# O nome que anuncia um segredo. O começo do nome não importa: `DB_PASSWORD` e `dbPassword` servem.
_NAME = (
    r"(?:secret|passw(?:or)?d|passphrase|pwd|(?<![a-z])pass|senha|token|credentials?|credencia(?:l|is)"
    r"|authorization|(?<![a-z])salt|(?<![a-z])chave|(?:api|access|private|secret|signing|encryption"
    r"|auth|account|master)[_-]?key|chave_(?:secreta|privada|api|de_acesso))s?"
    r"(?:[_-]?(?:base|fallbacks?|default|padrao|value|dev|prod|production|test|teste|local|id|\d+))*"
)
_TEXT = (
    r"(?:\b[rbfu]{1,2})?(?:\"\"\"[\s\S]*?\"\"\"|\'\'\'[\s\S]*?\'\'\'"
    r"|\"(?:[^\"\\\n]|\\.)*\"|\'(?:[^\'\\\n]|\\.)*\'|`[^`]*`)"
)
_JOINED = rf"{_TEXT}(?:[ \t]*(?:\+|\\\n)?[ \t]*{_TEXT})*"
_LISTED = rf"[(\[{{]\s*{_TEXT}(?:[\s,+]*{_TEXT})*"
_KIND = r"(?:\s*\??:\s*[A-Za-z_][\w.|\[\] ]{0,40}?)?"  # a anotação de tipo
_OR = r"(?:\bor\b|\|\||\?\?)"
_OTHERS = r"(?:\w+\s*=\s*[\w.]+\s*,\s*)*"  # como em `cast=str`, antes do valor padrão
_VALUES = [
    # SENHA = "x", {"senha": "x"}, senha: str = "x", conectar(senha="x"), SENHA = ["x", "y"]
    rf"{_NAME}[\"\']?\]?{_KIND}\s*(?:[=!]==?|:=|=>|=|:)\s*(?P<v>{_LISTED}|{_JOINED})",
    # config("SENHA", default="x"), os.environ.get("SENHA", "x")
    rf"\w\(\s*[\"\'][\w.-]{{0,60}}?{_NAME}[\"\']\s*,\s*{_OTHERS}(?:\w+\s*[=:]\s*)?(?P<v>{_JOINED})",
    # SENHA = Classe("x"), mas não SENHA = config("NOME")
    rf"{_NAME}{_KIND}\s*=\s*[\w.]+\((?!\s*[\"\'][A-Z][A-Z0-9_]*[\"\'])\s*(?P<v>{_JOINED})\s*\)",
    # os.getenv("SENHA") or "x", process.env.SENHA || "x"
    rf"{_NAME}[\"\']?\s*[)\]]?\s*{_OR}\s*(?P<v>{_JOINED})",
    rf"<[\w:.-]{{0,60}}?{_NAME}>(?P<v>[^<\n]+)</",
    # postgres://usuario:senha@servidor
    r"\b[a-z][a-z0-9+.-]{1,20}://[^\s:/@\"\'`]{0,100}:(?P<v>[^\s@/\"\'`]+)@",
    r"\b(?:Bearer|Basic)\s+(?P<v>[A-Za-z0-9+/_.=-]{16,})",
    r"(?P<v>django-insecure-[^\s\"\'`]+)",
    r"(?P<v>\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,})",
]
_VALUES = [re.compile(rule, re.IGNORECASE) for rule in _VALUES]
# Sem aspas, só em arquivo de configuração: no código, `senha = valor` é o nome de uma variável.
_CONFIG = re.compile(
    r"(?i)(^|/)(\.env[^/]*|dockerfile[^/]*|[^/]+\.(ya?ml|ini|cfg|conf|toml|properties|env|sh|txt|md))$"
)
_PLAIN = re.compile(
    rf"(?im)^[^\n=:#]{{0,80}}?{_NAME}[ \t]*[=:][ \t]*"
    r"(?P<v>[^\s\"\'`#][^\n#]*?)[ \t]*(?:[ \t]#.*)?\r?$"
)
# O que só aponta para o segredo, ou nem é um valor.
_POINTER = re.compile(
    r"(?i)\$\{?\w+\}?|\$\{\{[^{}]*\}\}|\{\{[^{}]*\}\}|\{%[^{}]*%\}|%\(\w+\)s|\{\w*\}|%s"
    r"|<[^<>]*>|true|false|null|none|nil|\d{1,5}|[|>][+-]?|[&*!].*|[\[{(].*"
)
_INNER = re.compile(rf"(?i){_TEXT}")
_OPEN = re.compile(r"(?i)^[rbfu]{0,2}(\"\"\"|\'\'\'|[\"\'`])")
_MARK = re.compile(r"OCULTO_[0-9a-f]{8}_\d+")


@dataclass
class Hidden:
    """O texto que pode ir à IA, e o que cada marcador esconde. `values` nunca sai do servidor."""

    text: str
    values: dict[str, str] = field(default_factory=dict)

    def restore(self, text: str) -> str | None:
        """Devolve os valores ao texto escrito pela IA. Marcador que não é deste arquivo é recusado:
        aceitar levaria uma senha a outro lugar, ou gravaria o marcador no projeto."""
        if set(_MARK.findall(text)) - set(self.values):
            return None
        return _MARK.sub(lambda found: self.values[found.group()], text)

    def cover(self, text: str) -> str:
        """Esconde os mesmos valores em outro texto, como a mensagem de um teste que falhou."""
        for mark, value in sorted(self.values.items(), key=lambda row: -len(row[1])):
            if len(value) >= 6:
                text = text.replace(value, mark)
        return text


def _spans(text: str, path: str):
    for rule in _VALUES:
        for found in rule.finditer(text):
            start, end = found.span("v")
            inner = list(_INNER.finditer(text, start, end))
            if not inner:
                yield start, end
            for piece in inner:
                size = len(_OPEN.match(piece.group()).group(1))
                opening = len(_OPEN.match(piece.group()).group())
                yield piece.start() + opening, piece.end() - size
    if _CONFIG.search(path):
        for found in _PLAIN.finditer(text):
            if not (path.lower().endswith((".md", ".txt")) and " " in found.group("v")):
                yield found.span("v")


def hide(text: str, path: str) -> Hidden:
    """Troca por marcadores os valores de senhas e chaves escritos no texto. Reconhece as formas
    comuns de atribuição, então pode falhar: segredo não deve ficar no código."""
    taken = set(_MARK.findall(text))
    prefix = f"OCULTO_{zlib.crc32(path.encode()):08x}_"
    marks, parts, last, number = {}, [], 0, 0
    for start, end in sorted(set(_spans(text, path)), key=lambda span: (span[0], -span[1])):
        value = text[start:end]
        if start < last or not value.strip() or _POINTER.fullmatch(value) or _MARK.search(value):
            continue
        while value not in marks:
            number += 1
            if (mark := f"{prefix}{number}") not in taken:
                marks[value] = mark
        parts += [text[last:start], marks[value]]
        last = end
    return Hidden("".join([*parts, text[last:]]), {mark: value for value, mark in marks.items()})
