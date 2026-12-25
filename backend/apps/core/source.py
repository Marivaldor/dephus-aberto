"""O que pode ser lido de um projeto de código. Vale para toda leitura, venha de onde vier: arquivo
com cara de segredo nunca é aberto, e texto com cara de chave nunca segue adiante."""

import re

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
