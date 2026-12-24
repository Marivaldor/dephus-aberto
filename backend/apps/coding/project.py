"""O que entra na cópia de um projeto e o que a IA pode mudar nela. Tudo aqui é texto na memória:
nada é gravado em disco nem executado."""

import difflib
import io
import re
import zipfile

MAX_ZIP = 10 * 1024**2
MAX_FILES = 300
MAX_FILE = 200_000
MAX_TOTAL = 3_000_000
MAX_CHANGED = 20
MAX_DIFF = 200_000

IGNORED = {
    ".git", ".hg", ".idea", ".mypy_cache", ".next", ".pytest_cache", ".ruff_cache", ".tox",
    ".venv", "__pycache__", "build", "dist", "node_modules", "target", "vendor", "venv",
}  # fmt: skip
_SECRET_NAME = re.compile(
    r"(?i)(^\.env(?!\.(example|exemplo|sample|template)$)|\.(pem|key|p12|pfx|jks|kdbx|keystore)$"
    r"|^id_(rsa|dsa|ecdsa|ed25519)|^\.(npmrc|pypirc|netrc|pgpass|htpasswd)$"
    r"|^(credentials?|secrets?)(\.|$))"
)
_SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bgh[pousr]_[A-Za-z0-9]{30,}"
    r"|\bgithub_pat_[A-Za-z0-9_]{30,}"
    r"|\bAKIA[A-Z0-9]{16}\b|\bsk-[A-Za-z0-9_-]{24,}|\bxox[abprs]-[A-Za-z0-9-]{20,}"
    r"|\bAIza[A-Za-z0-9_-]{35}"
)
# Mudar estes arquivos muda o que roda fora daqui, com outras permissões.
_PROTECTED = re.compile(
    r"(?i)^(\.github|\.gitlab|\.circleci|\.husky|\.git)/|^(\.gitlab-ci\.yml|\.gitmodules"
    r"|\.pre-commit-config\.yaml|jenkinsfile|azure-pipelines\.yml|bitbucket-pipelines\.yml)$"
)
_DEPENDENCIES = re.compile(
    r"(?i)(^|/)(requirements[^/]*\.txt|pyproject\.toml|setup\.(py|cfg)|package(-lock)?\.json"
    r"|pipfile(\.lock)?|[^/]+\.lock|dockerfile[^/]*|(docker-)?compose[^/]*\.ya?ml)$"
)
_TEST = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$")


class Refused(Exception):
    """O texto é mostrado ao dono."""


def safe(path: str) -> bool:
    parts = path.split("/")
    odd = re.search(r"[\x00-\x1f\x7f\\:]", path)
    return not odd and len(path) <= 300 and not {"", ".", ".."} & set(parts)


def is_test(path: str) -> bool:
    return bool(_TEST.search(path))


def blocked(path: str) -> str:
    """Por que o arquivo não entra na cópia, decidido só pelo nome."""
    if not safe(path):
        return "caminho inválido"
    return "pode conter segredo" if _SECRET_NAME.search(path.rpartition("/")[2]) else ""


def ignored(path: str) -> bool:
    return bool(IGNORED & set(path.split("/")[:-1]))


class Collector:
    """Junta os arquivos de uma origem, com os mesmos limites para todas."""

    def __init__(self):
        self.files: dict[str, str] = {}
        self.skipped: list[dict] = []
        self.total = 0

    def skip(self, path: str, reason: str) -> None:
        if len(self.skipped) < 100:
            self.skipped.append({"path": path[:300], "reason": reason})

    def wants(self, path: str, size: int) -> bool:
        if ignored(path):
            return False
        if reason := blocked(path) or ("grande demais" if size > MAX_FILE else ""):
            self.skip(path, reason)
            return False
        return True

    def check(self, count: int) -> None:
        if count > MAX_FILES:
            raise Refused(f"O projeto tem {count} arquivos. O limite é {MAX_FILES}.")

    def add(self, path: str, data: bytes) -> None:
        if len(data) > MAX_FILE:
            return self.skip(path, "grande demais")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return self.skip(path, "não é texto")
        if "\0" in text:
            return self.skip(path, "não é texto")
        if _SECRET_TEXT.search(text):
            return self.skip(path, "contém algo parecido com uma chave ou senha")
        self.total += len(text)
        if self.total > MAX_TOTAL:
            raise Refused("O projeto passa de 3 MB de texto.")
        self.files[path] = text

    def result(self) -> dict:
        if not self.files:
            raise Refused("Nenhum arquivo de texto foi encontrado no projeto.")
        return {"files": self.files, "skipped": self.skipped}


def from_zip(content: bytes) -> dict:
    found = Collector()
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as package:
            entries = [e for e in package.infolist() if not e.is_dir()]
            if len(entries) > 20_000:
                raise Refused("O pacote tem arquivos demais. Tire pastas como node_modules.")
            root = _root([e.filename for e in entries])
            wanted = []
            for entry in entries:
                path = entry.filename.removeprefix(root)
                if entry.external_attr >> 28 == 0o12:  # atalho para outro arquivo
                    found.skip(path, "é um atalho")
                elif found.wants(path, entry.file_size):
                    wanted.append((path, entry))
            found.check(len(wanted))
            for path, entry in wanted:
                with package.open(entry) as file:
                    found.add(path, file.read(MAX_FILE + 1))  # o tamanho declarado pode mentir
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError) as exc:
        raise Refused("O arquivo não é um .zip válido.") from exc
    except ValueError as exc:
        raise Refused("O arquivo não é um .zip válido.") from exc
    return found.result()


def _root(names: list[str]) -> str:
    """Quem compacta a pasta deixa tudo dentro dela."""
    first = names[0].split("/")[0] + "/" if names else ""
    return first if first and all(name.startswith(first) for name in names) else ""


def apply(files: dict, changes: dict, edits: list) -> tuple[dict, list[str]]:
    """Aplica as edições da IA sobre a cópia. Devolve as mudanças e o que foi recusado."""
    changes, refused = dict(changes), []
    for edit in edits[:60]:
        path = edit.get("path") if isinstance(edit, dict) else None
        if not isinstance(path, str) or not safe(path):
            refused.append("Uma edição veio sem um caminho válido.")
            continue
        now = changes.get(path, files.get(path))
        if _PROTECTED.search(path) or blocked(path) or ignored(path):
            refused.append(f"{path}: este arquivo não pode ser alterado por aqui.")
        elif edit.get("delete") is True:
            if now is None:
                refused.append(f"{path}: o arquivo não existe.")
            else:
                changes[path] = None
        elif isinstance(edit.get("content"), str):
            changes[path] = edit["content"]
        elif isinstance(edit.get("find"), str) and isinstance(edit.get("replace"), str):
            times = now.count(edit["find"]) if now and edit["find"] else 0
            if times == 1:
                changes[path] = now.replace(edit["find"], edit["replace"])
            else:
                refused.append(f"{path}: o trecho a trocar aparece {times} vezes, e precisa ser 1.")
        else:
            refused.append(f"{path}: a edição não diz o que mudar.")
    for path, text in list(changes.items()):
        if text == files.get(path):  # voltou ao original
            del changes[path]
        elif text is not None and (len(text) > MAX_FILE or "\0" in text):
            del changes[path]
            refused.append(f"{path}: o arquivo ficaria grande demais ou inválido.")
        elif text is not None and _SECRET_TEXT.search(text):
            del changes[path]
            refused.append(f"{path}: a edição traz algo parecido com uma chave ou senha.")
    for path in list(changes)[MAX_CHANGED:]:
        del changes[path]
        refused.append(f"{path}: a correção passa de {MAX_CHANGED} arquivos.")
    return changes, refused


def warnings(files: dict, changes: dict) -> list[str]:
    """O que o dono precisa olhar com mais cuidado. Vem de regras, não da IA."""
    found = []
    tests = [p for p in changes if is_test(p) and p in files]
    if tests:
        found.append(
            f"Altera testes que já existiam: {', '.join(tests)}. Veja se a exigência caiu."
        )
    if gone := [p for p, text in changes.items() if text is None]:
        found.append(f"Apaga arquivos: {', '.join(gone)}.")
    if risky := [p for p in changes if _DEPENDENCIES.search(p)]:
        found.append(f"Altera dependências ou a forma de rodar: {', '.join(risky)}.")
    return found


def _lines(text: str | None) -> list[str]:
    return [] if text is None else re.findall(r"[^\n]*\n|[^\n]+$", text)


def diff(files: dict, changes: dict, modes: dict | None = None) -> str:
    """No formato do Git: `git apply` aplica e `git apply -R` desfaz."""
    parts = []
    for path in sorted(changes):
        old, new = files.get(path), changes[path]
        if old == new:
            continue
        mode = (modes or {}).get(path, "100644")
        parts.append(f"diff --git a/{path} b/{path}\n")
        if old is None:
            parts.append(f"new file mode {mode}\n")
        elif new is None:
            parts.append(f"deleted file mode {mode}\n")
        rows = difflib.unified_diff(
            _lines(old),
            _lines(new),
            "/dev/null" if old is None else f"a/{path}",
            "/dev/null" if new is None else f"b/{path}",
        )
        for row in rows:
            if row.startswith(("--- ", "+++ ")) and " " in path:
                row = row.rstrip("\n") + "\t\n"  # é assim que o Git marca nomes com espaço
            parts.append(row if row.endswith("\n") else f"{row}\n\\ No newline at end of file\n")
    return "".join(parts)
