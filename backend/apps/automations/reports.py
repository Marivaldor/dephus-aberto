"""Relatórios por regras fixas, sem IA. Só leem, dentro do contexto da automação."""

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.utils import timezone

from apps.agenda.models import between
from apps.automations.measures import day_bounds
from apps.github import services as github
from apps.github.models import Kind as GithubKind
from apps.heartbeat.collectors import COLLECTORS
from apps.heartbeat.engine import rules
from apps.heartbeat.models import Signal
from apps.memory.models import Kind, MemoryItem
from apps.policy.models import ActionRequest, Status
from apps.todo.models import Task
from apps.todo.services import overdue

MAX_ITEMS = 30


@dataclass(frozen=True)
class Report:
    label: str
    description: str
    build: Callable  # () -> [{"title": ..., "items": [...]}]
    system: bool = False  # só no contexto Infraestrutura


def _section(title: str, rows) -> dict:
    items = list(rows)
    extra = [f"e mais {len(items) - MAX_ITEMS}"] if len(items) > MAX_ITEMS else []
    return {"title": title, "items": items[:MAX_ITEMS] + extra}


def _date(moment) -> str:
    return f"{timezone.localtime(moment):%d/%m/%Y}"


def _who(task) -> str:
    return f", com {task.responsible}" if task.responsible else ", sem responsável"


def _due(tasks):
    return (f"{t.title} (prazo {t.due_date:%d/%m/%Y}{_who(t)})" for t in tasks)


def week_start():
    today, _ = day_bounds()
    return today - timedelta(days=today.weekday())


def week_plan():
    """O que pede atenção, do mais urgente ao menos definido."""
    today, _ = day_bounds()
    end = week_start() + timedelta(days=7)
    waiting = Task.objects.filter(done_at=None)
    return [
        _section("Atrasadas", _due(overdue())),
        _section(
            "Com prazo até domingo",
            _due(waiting.filter(due_date__gte=today.date(), due_date__lt=end.date())),
        ),
        _section("Sem prazo", (f"{t.title}{_who(t)}" for t in waiting.filter(due_date=None))),
        _section(
            "Compromissos até domingo",
            (
                f"{timezone.localtime(e.starts_at):{'%d/%m' if e.all_day else '%d/%m às %H:%M'}}: "
                f"{e.title}"
                for e in between(today, end)
            ),
        ),
    ]


def week_closing():
    since = week_start()
    decisions = MemoryItem.objects.usable().filter(kind=Kind.DECISION, created_at__gte=since)
    pending = ActionRequest.objects.filter(status=Status.PENDING, expires_at__gt=timezone.now())
    decided = ActionRequest.objects.filter(finished_at__gte=since).exclude(status=Status.CANCELLED)
    # As tarefas atrasadas já aparecem pelo nome. O sinal delas repetiria a informação.
    signals = Signal.objects.filter(resolved_at=None).exclude(collector="tarefas-atrasadas")
    return [
        _section(
            "Entregas",
            (
                f"{t.title} (concluída em {_date(t.done_at)})"
                for t in Task.objects.filter(done_at__gte=since).order_by("done_at")
            ),
        ),
        _section("Decisões", (m.text for m in decisions.order_by("created_at"))),
        _section("Bloqueios e atrasos", [*_due(overdue()), *(s.title for s in signals)]),
        _section(
            "Aprovações",
            [
                *(f"{a.summary} (aguarda você)" for a in pending),
                *(f"{a.summary} ({a.get_status_display().lower()})" for a in decided),
            ],
        ),
    ]


def idle():
    days = rules()["tarefas-paradas"].threshold
    now = timezone.now()
    tasks = Task.objects.filter(done_at=None, updated_at__lt=now - timedelta(days=days))
    return [
        _section(
            f"Sem atualização há mais de {days} dias",
            (
                f"{t.title}: última atividade em {_date(t.updated_at)}, "
                f"há {(now - t.updated_at).days} dias{_who(t)}"
                for t in tasks.order_by("updated_at")
            ),
        )
    ]


def projects():
    """Issues por prioridade, tirada das etiquetas, e o que espera o dono."""
    issues = list(github.items().filter(kind=GithubKind.ISSUE))
    levels = ("Prioridade alta", "Prioridade normal ou não informada", "Prioridade baixa")
    gaps = [
        f"{r.name}: {r.error or 'sem leitura recente'}"
        for r in github.repositories()
        if r.error or github.is_stale(r)
    ]
    return [
        *(
            _section(name, [f"{i.repository.name} {i}" for i in issues if github.priority(i) == n])
            for n, name in enumerate(levels)
        ),
        _section("Esperam sua revisão", (f"{i.repository.name} {i}" for i in github.reviews())),
        _section(
            "Testes com falha",
            (f"{c.repository.name}: {c.workflow} em {c.branch}" for c in github.failing()),
        ),
        *([_section("Leitura incompleta", gaps)] if gaps else []),
    ]


def _disks():
    seen = set()
    for path in settings.DISK_PATHS:
        stats, device = os.statvfs(path), os.stat(path).st_dev
        if device in seen:
            continue
        seen.add(device)
        used = stats.f_blocks - stats.f_bfree
        percent = 100 * used / ((used + stats.f_bavail) or 1)
        free = f"{stats.f_bavail * stats.f_frsize / 1024**3:.1f}".replace(".", ",")
        yield f"{path}: {percent:.0f}% em uso, {free} GB livres"


def server():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_database_size(current_database())")
        size = cursor.fetchone()[0] / 1024**2
    limit = rules()["disco"].threshold
    return [
        _section("Disco", _disks()),
        _section("Banco do Dephus", [f"{size:.0f} MB"]),
        _section(
            "Como investigar, só com leitura",
            [
                "docker system df: espaço de imagens, contêineres e volumes",
                "docker ps -s: quanto cada contêiner grava",
                "journalctl --disk-usage: tamanho dos registros do sistema",
                f"O alerta começa em {limit}% de uso. O Dephus não apaga nada do servidor.",
            ],
        ),
    ]


REPORTS = {
    "semana": Report(
        "Pendências da semana",
        "Tarefas atrasadas, com prazo na semana e sem prazo, e os compromissos.",
        week_plan,
    ),
    "fechamento": Report(
        "Fechamento da semana",
        "Entregas, decisões, bloqueios e aprovações desde segunda-feira.",
        week_closing,
    ),
    "paradas": Report(
        "Tarefas sem atualização",
        f"Última atividade de cada uma. O prazo é o da regra {COLLECTORS['tarefas-paradas'].label}"
        " no Monitoramento.",
        idle,
    ),
    "github": Report(
        "Projetos no GitHub",
        "Issues em aberto por prioridade das etiquetas, revisões pedidas e testes com falha.",
        projects,
    ),
    "servidor": Report(
        "Diagnóstico do servidor",
        "Uso do disco, tamanho do banco e comandos de leitura para investigar.",
        server,
        system=True,
    ),
}
