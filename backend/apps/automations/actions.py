"""O que uma automação pode fazer. `plan` só lê e serve à simulação; `apply` grava."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

from django.utils import timezone

from apps.automations.definition import NoticeAction, ReportAction, TaskAction
from apps.automations.reports import REPORTS
from apps.contexts.models import AutonomyLevel
from apps.notifications import services as notifications
from apps.notifications.models import Kind
from apps.policy import gate
from apps.todo.services import CREATE

SOURCE = "automacao"


@dataclass
class Plan:
    text: str  # o que será feito, em uma frase
    apply: Callable  # (execução) -> o que foi feito
    report: list[dict] = field(default_factory=list)


def _notify(context, run, **options):
    # No nível Observador, nada interrompe: o aviso espera o próximo resumo.
    if context.autonomy_level == AutonomyLevel.OBSERVER:
        options["defer"] = True
    notifications.notify(context, source=SOURCE, reference=run.pk, **options)


def _report(context, name: str, action: ReportAction, cause: str) -> Plan:
    report = REPORTS[action.report]
    sections = report.build()
    total = sum(len(section["items"]) for section in sections)
    parts = [f"{s['title']}: {len(s['items'])}" for s in sections if s["items"]]

    def apply(run):
        run.report = [*run.report, *sections]
        _notify(
            context,
            run,
            kind=Kind.INFO,
            title=name,
            body=". ".join(parts) + "." if total else "Nenhum item nas fontes consultadas.",
            link=f"/automacoes?execucao={run.pk}",
        )
        return f"Relatório pronto: {report.label}."

    return Plan(f"Gerar o relatório {report.label} e avisar", apply, sections)


def _notice(context, name: str, action: NoticeAction, cause: str) -> Plan:
    def apply(run):
        _notify(
            context,
            run,
            kind=Kind.INFO,
            title=action.title,
            body="\n".join(filter(None, [cause, action.body])),
            link="/automacoes",
        )
        return f"Aviso: {action.title}."

    return Plan(f"Avisar: {action.title}", apply)


def _task(context, name: str, action: TaskAction, cause: str) -> Plan:
    due = None
    if action.due_in_days is not None:
        due = timezone.localdate() + timedelta(days=action.due_in_days)
    notes = "\n".join(filter(None, [action.notes, cause]))[:2000]
    preview = [action.title, *([notes] if notes else [])]
    preview.append(f"Prazo em {due:%d/%m/%Y}" if due else "Sem prazo")
    summary = f"Criar a tarefa {action.title}"[:300]

    if context.autonomy_level < AutonomyLevel.COPILOT:

        def suggest(run):
            _notify(
                context,
                run,
                kind=Kind.SUGGESTION,
                title=name,
                body=f"Sugestão: {summary}.",
                link=f"/tarefas?contexto={context.slug}",
            )
            return f"Sugestão enviada: {summary}."

        return Plan(f"Sugerir: {summary}. Este contexto não prepara ações", suggest)

    alone = gate.runs_alone(context, CREATE)

    def propose(run):
        request = gate.propose(
            context,
            CREATE,
            {"titulo": action.title, "notas": notes, "prazo": due and due.isoformat()},
            summary=summary,
            preview=preview,
            source=SOURCE,
            reference=run.pk,
        )
        if request is None:
            return "Nada foi preparado: a política do contexto não permitiu."
        if request.reference != run.pk:
            return f"Já havia um pedido igual em aberto: {summary}."
        if not alone:
            _notify(
                context,
                run,
                kind=Kind.APPROVAL,
                title=name,
                body=f"{summary}?",
                link="/aprovacoes",
            )
        return f"{summary}: " + ("autorização permanente." if alone else "aguarda sua aprovação.")

    how = "com autorização permanente" if alone else "e pedir sua aprovação"
    return Plan(f"{summary} {how}", propose)


PLANNERS = {ReportAction: _report, NoticeAction: _notice, TaskAction: _task}


def plan(context, name: str, action, cause: str = "") -> Plan:
    return PLANNERS[type(action)](context, name, action, cause)
