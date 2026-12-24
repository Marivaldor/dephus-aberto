"""Ata em Markdown. O que veio da transcrição é escapado para não virar marcação."""

import re

from django.utils import timezone

from apps.meetings.models import Kind, Meeting, Status

SECTIONS = {
    Kind.DECISION: "Decisões",
    Kind.PENDING: "Pendências",
    Kind.PROPOSAL: "Propostas discutidas, sem decisão",
    Kind.QUESTION: "Dúvidas em aberto",
}


def _safe(text: str) -> str:
    return re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", " ".join(text.split()))


def coverage(meeting: Meeting) -> str:
    """O aviso de que a ata não cobre a reunião inteira, ou vazio."""
    if not meeting.total_lines or meeting.read_lines >= meeting.total_lines:
        return ""
    return (
        f"A IA leu {meeting.read_lines} de {meeting.total_lines} falas. "
        "O restante da reunião não está nesta ata."
    )


def _deadline(item) -> str:
    if item.due_date:
        said = f" (dito: “{_safe(item.due_words)}”)" if item.due_words else ""
        return f"prazo {item.due_date:%d/%m/%Y}{said}"
    return f"prazo a definir (dito: “{_safe(item.due_words)}”)" if item.due_words else "sem prazo"


def markdown(meeting: Meeting) -> str:
    when = timezone.localtime(meeting.starts_at)
    lines = [f"# {_safe(meeting.title)}", "", f"Data: {when:%d/%m/%Y %H:%M}, horário de Brasília."]
    if meeting.participants:
        lines.append(f"Participantes: {_safe(', '.join(meeting.participants))}.")
    if meeting.status != Status.APPROVED:
        lines.append("Rascunho, ainda não aprovado.")
    if gap := coverage(meeting):
        lines.append(gap)
    lines.append("")
    for title, texts in (("Pauta", meeting.agenda), ("Assuntos tratados", meeting.topics)):
        if texts:
            lines += [f"## {title}", "", *(f"- {_safe(text)}" for text in texts), ""]
    items = list(meeting.items.all())
    for kind, title in SECTIONS.items():
        chosen = [item for item in items if item.kind == kind]
        lines += [f"## {title}", ""]
        for item in chosen:
            text = f"- {_safe(item.text)}"
            if kind == Kind.PENDING:
                text += f" ({_safe(item.responsible) or 'sem responsável'}, {_deadline(item)})"
            lines.append(text)
            if item.quote:
                changed = ", texto ajustado na revisão" if item.edited else ""
                lines.append(f"  - Fala {item.line}{changed}: “{_safe(item.quote)}”")
        lines += [] if chosen else ["Nenhuma registrada."]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
