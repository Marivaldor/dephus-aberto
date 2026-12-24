"""Relatório em Markdown. Textos de fora são escapados para não virarem marcação."""

import re

from django.utils import timezone

from apps.research.models import Research


def _safe(text: str) -> str:
    return re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", text)


def _refs(numbers: list[int]) -> str:
    return "".join(f" [{number}]" for number in numbers) or " (sem fonte indicada)"


def markdown(research: Research) -> str:
    report = research.report or {}
    lines = [f"# {_safe(research.question)}", ""]
    ended = timezone.localtime(research.finished_at or research.created_at)
    lines += [f"Situação: {research.get_status_display()}. {ended:%d/%m/%Y %H:%M}.", ""]
    if research.scope:
        lines += [f"Escopo: {_safe(research.scope)}", ""]
    if research.reason:
        lines += [f"Observação: {_safe(research.reason)}", ""]
    lines += ["## Síntese", ""]
    for part in report.get("summary", []):
        lines += [_safe(part["text"]) + _refs(part["sources"]), ""]
    if report.get("divergences"):
        lines += ["## Divergências", ""]
        for item in report["divergences"]:
            lines += [f"### {_safe(item['topic'])}", ""]
            lines += [f"- {_safe(p['text'])} [{p['source']}]" for p in item["positions"]]
            lines += ["", f"O que permanece incerto: {_safe(item['open'])}", ""]
    for title, key in (
        ("Incertezas", "uncertainties"),
        ("Lacunas", "gaps"),
        ("Próximos passos", "next_steps"),
    ):
        if report.get(key):
            lines += [f"## {title}", "", *(f"- {_safe(text)}" for text in report[key]), ""]
    cited = {f["source"] for f in research.findings}
    lines += ["## Fontes", ""]
    for source in research.sources.all():
        if source.number not in cited:
            continue
        kind = "primária" if source.primary else "secundária"
        url = source.url.replace("(", "%28").replace(")", "%29").replace(" ", "%20")
        seen = timezone.localtime(source.retrieved_at)
        published = _safe(source.published) or "não informada"
        lines += [
            f"{source.number}. [{_safe(source.title or source.url)}]({url})  ",
            f"   Publicação: {published}. Consulta: {seen:%d/%m/%Y}. Fonte {kind}, segundo a IA.",
        ]
        lines += [
            f"   - “{_safe(f['quote'])}”" for f in research.findings if f["source"] == source.number
        ]
    return "\n".join(lines).rstrip() + "\n"
