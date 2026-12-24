from datetime import date, timedelta

from django.utils import timezone

from apps.todo.models import Task

RESCHEDULE = "tarefas.reagendar"
CREATE = "tarefas.criar"


def overdue():
    return Task.objects.filter(done_at=None, due_date__lt=timezone.localdate())


def next_workday(day: date) -> date:
    """Próximo dia útil, sem considerar feriados."""
    day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def reschedule(context, arguments) -> str:
    """Só mexe no que continua atrasado: o dono pode ter resolvido algo enquanto isso."""
    due = date.fromisoformat(arguments["data"])
    changed = overdue().filter(context=context, pk__in=arguments["tarefas"])
    count = changed.update(due_date=due, updated_at=timezone.now())
    noun = "tarefa reagendada" if count == 1 else "tarefas reagendadas"
    return f"{count} {noun} para {due:%d/%m/%Y}."


def create(context, arguments) -> str:
    due = arguments["prazo"]
    task = Task.objects.create(
        owner_id=context.owner_id,
        context=context,
        title=arguments["titulo"],
        notes=arguments["notas"],
        due_date=due and date.fromisoformat(due),
    )
    return f"Tarefa criada: {task.title}."
