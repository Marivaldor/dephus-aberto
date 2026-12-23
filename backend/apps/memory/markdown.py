"""Exportação e importação. O banco é a fonte única: um arquivo só entra após comparação."""

import re
import uuid
from dataclasses import dataclass
from datetime import date

from django.db import transaction
from django.utils import timezone

from apps.memory import services
from apps.memory.models import Kind, MemoryItem, Origin, Status

LINE = re.compile(r"^[-*]\s+(?P<text>.+?)\s*(?:<!--\s*(?P<meta>.*?)\s*-->)?\s*$")
MAX_ENTRIES = 1000


def export(context, items) -> str:
    today = timezone.localdate().strftime("%d/%m/%Y")
    lines = [
        f"# Memórias do Dephus: {context.name}",
        "",
        f"Exportado em {today}. Somente memórias ativas. Editar este arquivo não muda o Dephus: "
        "use Importar para comparar e confirmar.",
    ]
    for kind in Kind:
        group = [item for item in items if item.kind == kind]
        if group:
            lines += ["", f"## {kind.label}", ""]
        for item in group:
            meta = [
                f"id={item.pk}",
                f"importancia={item.importance}",
                f"origem={item.origin}",
                f"criada={timezone.localtime(item.created_at).date()}",
            ]
            if item.valid_until:
                meta.append(f"validade={item.valid_until}")
            lines.append(f"- {item.text} <!-- {' '.join(meta)} -->")
    return "\n".join(lines) + "\n"


@dataclass
class Entry:
    key: str
    kind: str
    text: str
    importance: int
    valid_until: date | None
    state: str = "nova"  # nova, alterada, igual ou excluida
    current: MemoryItem | None = None


def _valid(convert, value):
    try:
        return convert(value) if value else None
    except ValueError:
        return None


def compare(context, content: str) -> list[Entry]:
    kinds = {k.label.lower(): k.value for k in Kind}
    current = {item.pk: item for item in MemoryItem.objects.filter(status=Status.ACTIVE)}
    kind, entries, seen = Kind.FACT.value, [], set()
    for line in content.splitlines():
        if line.startswith("#"):
            kind = kinds.get(line.lstrip("# ").strip().lower(), kind)
            continue
        match = LINE.match(line)
        if not match:
            continue
        text = services.clean(match["text"])[:1000]
        key = services.fingerprint(text)
        if len(text) < 3 or key in seen or len(entries) >= MAX_ENTRIES:
            continue
        seen.add(key)
        meta = dict(p.split("=", 1) for p in (match["meta"] or "").split() if "=" in p)
        importance = _valid(int, meta.get("importancia")) or 3
        entry = Entry(
            key=key,
            kind=kind,
            text=text,
            importance=min(max(importance, 1), 5),
            valid_until=_valid(date.fromisoformat, meta.get("validade")),
        )
        same = current.get(_valid(uuid.UUID, meta.get("id")))
        if services.is_known(context.pk, text):
            entry.state = "igual"
        elif services.was_forgotten(context.pk, text):
            entry.state = "excluida"
        elif same is not None:
            entry.state, entry.current = "alterada", same
        entries.append(entry)
    return entries


@transaction.atomic
def apply(context, entries: list[Entry], selected: set[str]) -> int:
    chosen = [e for e in entries if e.key in selected and e.state != "igual"]
    for entry in chosen:
        item = MemoryItem(
            owner_id=context.owner_id,
            context=context,
            kind=entry.kind,
            text=entry.text,
            importance=entry.importance,
            valid_until=entry.valid_until,
            origin=Origin.IMPORT,
        )
        services.activate(item, replacing=entry.current)
    return len(chosen)
