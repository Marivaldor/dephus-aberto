"""Números que uma condição pode consultar. Só leem, dentro do contexto da automação."""

from datetime import timedelta

from django.utils import timezone

from apps.agenda.models import between
from apps.github import services as github
from apps.policy.models import ActionRequest, Status
from apps.todo.models import Task
from apps.todo.services import overdue


def day_bounds():
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def _open():
    return Task.objects.filter(done_at=None)


MEASURES = {
    "tarefas-abertas": ("Tarefas em aberto", lambda: _open().count()),
    "tarefas-atrasadas": ("Tarefas atrasadas", lambda: overdue().count()),
    "tarefas-hoje": (
        "Tarefas com prazo hoje",
        lambda: _open().filter(due_date=timezone.localdate()).count(),
    ),
    "compromissos-hoje": ("Compromissos hoje", lambda: between(*day_bounds()).count()),
    "aprovacoes-pendentes": (
        "Aprovações pendentes",
        lambda: ActionRequest.objects.filter(
            status=Status.PENDING, expires_at__gt=timezone.now()
        ).count(),
    ),
    "github-revisoes": (
        "Pull requests à espera da sua revisão",
        lambda: github.reviews().count(),
    ),
    "github-falhas": ("Testes com falha no GitHub", lambda: github.failing().count()),
}
