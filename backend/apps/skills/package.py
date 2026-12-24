"""Pacote .zip de uma Skill: SKILL.md, scripts/main.py e tests/cases.json."""

import io
import json
import zipfile

from apps.skills.manifest import Invalid
from apps.skills.models import SkillVersion

MAX_ZIP = 512 * 1024
FILES = {"SKILL.md": "document", "scripts/main.py": "script", "tests/cases.json": "tests"}


def dump(version: SkillVersion) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("SKILL.md", version.document)
        if version.script:
            package.writestr("scripts/main.py", version.script)
            cases = json.dumps(version.tests, ensure_ascii=False, indent=2)
            package.writestr("tests/cases.json", cases)
    return buffer.getvalue()


def load(content: bytes) -> dict:
    """Nada é gravado em disco e só entram os três arquivos conhecidos."""
    found = {}
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as package:
            entries = [entry for entry in package.infolist() if not entry.is_dir()]
            root = _root([entry.filename for entry in entries])
            for entry in entries:
                name = entry.filename.removeprefix(root)
                if name not in FILES:
                    raise Invalid(
                        f"O pacote tem um arquivo que não é aceito: {name[:80]}. "
                        "Só entram SKILL.md, scripts/main.py e tests/cases.json."
                    )
                with package.open(entry) as file:
                    data = file.read(MAX_ZIP + 1)  # o tamanho declarado pode mentir
                if len(data) > MAX_ZIP:
                    raise Invalid(f"{name} é grande demais.")
                found[FILES[name]] = data.decode("utf-8-sig")
        found["tests"] = json.loads(found.get("tests") or "[]")
    except Invalid:
        raise
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, ValueError) as exc:
        raise Invalid("O arquivo não é um pacote .zip válido de Skill.") from exc
    if "document" not in found:
        raise Invalid("O pacote não tem SKILL.md.")
    return {"script": "", **found}


def _root(names: list[str]) -> str:
    """Aceita o pacote com tudo dentro de uma pasta, como o de quem compacta a pasta."""
    first = names[0].split("/")[0] + "/" if names else ""
    return first if f"{first}SKILL.md" in names else ""
