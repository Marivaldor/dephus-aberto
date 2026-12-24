"""Dados do contexto que uma Skill ou uma ferramenta do chat pode receber. Só leitura."""

from datetime import timedelta

from django.utils import timezone

from apps.agenda.models import between
from apps.todo.models import Task

LIMIT = 200
DAYS = 60


def tasks(context) -> list[dict]:
    return [
        {
            "titulo": task.title,
            "notas": task.notes,
            "responsavel": task.responsible,
            "prazo": task.due_date and task.due_date.isoformat(),
        }
        for task in Task.objects.filter(context=context, done_at=None)[:LIMIT]
    ]


def events(context, start=None, end=None) -> list[dict]:
    start = start or timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    end = min(end or start + timedelta(days=DAYS), start + timedelta(days=DAYS))
    return [
        {
            "titulo": event.title,
            "inicio": timezone.localtime(event.starts_at).isoformat(timespec="minutes"),
            "fim": timezone.localtime(event.ends_at).isoformat(timespec="minutes"),
            "local": event.location,
            "confirmado": event.confirmed,
            "dia_inteiro": event.all_day,
        }
        for event in between(start, end).filter(context=context)[:LIMIT]
    ]


SOURCES = {"tarefas": tasks, "agenda": events}


def collect(context, permissions) -> dict:
    return {name: SOURCES[name](context) for name in permissions}
