"""Coletores: só leem. Devolvem observações; quem decide é o motor, com regras fixas."""

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from apps.agenda.models import between, calendars
from apps.agenda.services import CREATE as CREATE_EVENT
from apps.agenda.services import conflicts
from apps.ai import catalog, costs
from apps.chat.retention import CLEAN, past_retention
from apps.gcalendar import services as gcalendar
from apps.gcalendar.models import Connection as GoogleConnection
from apps.gcalendar.models import State as GoogleState
from apps.github import services as github
from apps.github.models import Connection, Kind, Repository
from apps.github.models import State as GithubState
from apps.mcp import services as mcp
from apps.mcp.models import State as McpState
from apps.meetings.preparation import Related, focus_block
from apps.notion import services as notion
from apps.notion.models import Connection as NotionConnection
from apps.notion.models import State as NotionState
from apps.todo.models import Task
from apps.todo.services import RESCHEDULE, next_workday, overdue

MAX_ITEMS = 200


@dataclass(frozen=True)
class Action:
    tool: str
    arguments: dict
    summary: str
    preview: list[str]


@dataclass(frozen=True)
class Observation:
    subject: str
    title: str
    detail: str = ""
    level: int = 1
    items: list[str] = field(default_factory=list)
    urgency: int = 3
    impact: int = 3
    relevance: int = 3
    confidence: int = 100
    critical: bool = False
    link: str = ""
    action: Action | None = None


@dataclass(frozen=True)
class Collector:
    key: str
    label: str
    description: str
    read: Callable  # (context, limite, nível anterior por assunto) -> observações
    threshold: int | None = None
    unit: str = ""
    maximum: int = 100
    system: bool = False  # roda uma vez, no contexto Infraestrutura


def _level(value: float, limits: list[int], previous: int, slack: int) -> int:
    """Para baixar de nível é preciso recuar `slack` pontos. Evita avisos em zigue-zague."""
    return sum(
        value >= limit - (slack if previous > position else 0)
        for position, limit in enumerate(limits)
    )


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _preview(rows: list[str]) -> list[str]:
    return rows[:20] + ([f"e mais {len(rows) - 20}"] if len(rows) > 20 else [])


def disk(context, threshold, previous):
    seen = set()
    for path in settings.DISK_PATHS:
        stats, device = os.statvfs(path), os.stat(path).st_dev
        if device in seen:
            continue
        seen.add(device)
        used = stats.f_blocks - stats.f_bfree
        percent = 100 * used / ((used + stats.f_bavail) or 1)
        level = _level(percent, [threshold, max(95, threshold + 1)], previous.get(path, 0), 3)
        if level:
            free = stats.f_bavail * stats.f_frsize / 1024**3
            yield Observation(
                subject=path,
                title=f"Disco do servidor em {percent:.0f}% de uso",
                detail=f"Restam {free:.1f} GB livres em {path}.",
                level=level,
                urgency=4,
                impact=5,
                critical=level > 1,
            )


def memory(context, threshold, previous):
    lines = (line.split() for line in Path("/proc/meminfo").read_text().splitlines())
    values = {parts[0].rstrip(":"): int(parts[1]) for parts in lines}
    percent = 100 * (1 - values["MemAvailable"] / values["MemTotal"])
    level = _level(percent, [threshold], previous.get("memoria", 0), 5)
    if level:
        yield Observation(
            subject="memoria",
            title=f"Memória do servidor em {percent:.0f}% de uso",
            detail=f"Restam {values['MemAvailable'] / 1024**2:.1f} GB disponíveis.",
            urgency=3,
            impact=4,
        )


def ai_cost(context, threshold, previous):
    limit = costs.get_settings(context.owner_id).monthly_limit_usd
    if not limit:
        return
    spent = costs.spent()
    percent = float(100 * spent / limit)
    # O mês entra no assunto: a virada encerra o aviso antigo e permite um novo.
    subject = f"{timezone.localdate():%Y-%m}"
    level = _level(percent, [threshold, 100], previous.get(subject, 0), 0)
    if level:
        full = " Novas chamadas podem ser bloqueadas." if level > 1 else ""
        yield Observation(
            subject=subject,
            title=f"Gasto de IA em {percent:.0f}% do teto mensal",
            detail=f"US$ {spent:.2f} de US$ {limit:.2f}.{full}",
            level=level,
            urgency=4,
            impact=4,
            link="/ia",
        )


def ai_balance(context, threshold, previous):
    known = catalog.providers()
    for slug, reason in costs.exhausted().items():
        if slug not in known:
            continue
        plan = reason == costs.PLAN_LIMIT
        yield Observation(
            subject=slug,
            title=f"{'Limite atingido' if plan else 'Saldo esgotado'}: {known[slug].name}",
            detail="O modelo reserva responde enquanto isso, se houver um configurado. "
            + ("Veja o uso nas configurações do ChatGPT." if plan else "Recarregue no provedor."),
            urgency=4,
            impact=4,
            link="/ia",
        )


def overdue_tasks(context, threshold, previous):
    tasks = list(overdue().filter(context=context)[:MAX_ITEMS])
    if not tasks:
        return
    due = next_workday(timezone.localdate())
    title = _count(len(tasks), "tarefa atrasada", "tarefas atrasadas")
    ids = sorted(str(task.pk) for task in tasks)
    yield Observation(
        subject="atrasadas",
        title=title,
        detail="; ".join(_preview([task.title for task in tasks])),
        items=ids,
        urgency=4,
        impact=3,
        link=f"/tarefas?contexto={context.slug}",
        action=Action(
            tool=RESCHEDULE,
            arguments={"tarefas": ids, "data": due.isoformat()},
            summary=f"Mudar o prazo de {title} para {due:%d/%m/%Y}",
            preview=_preview([f"{t.title} (era {t.due_date:%d/%m/%Y})" for t in tasks]),
        ),
    )


def idle_tasks(context, threshold, previous):
    limit = timezone.now() - timedelta(days=threshold)
    today = timezone.localdate()
    tasks = list(
        Task.objects.filter(context=context, done_at=None, updated_at__lt=limit).exclude(
            due_date__lt=today
        )[:MAX_ITEMS]
    )
    if tasks:
        name = _count(len(tasks), "tarefa sem atualização", "tarefas sem atualização")
        yield Observation(
            subject="paradas",
            title=f"{name} há mais de {_count(threshold, 'dia', 'dias')}",
            detail="; ".join(_preview([task.title for task in tasks])),
            items=sorted(str(task.pk) for task in tasks),
            urgency=2,
            impact=3,
            link=f"/tarefas?contexto={context.slug}",
        )


def old_conversations(context, threshold, previous):
    found = list(past_retention(context)[:MAX_ITEMS])
    if found:
        name = _count(len(found), "conversa", "conversas")
        ids = sorted(str(c.pk) for c in found)
        yield Observation(
            subject="retencao",
            title=f"{name} além do prazo de retenção",
            detail=f"O contexto guarda conversas por {context.retention_days} dias sem uso.",
            items=ids,
            urgency=2,
            impact=3,
            action=Action(
                tool=CLEAN,
                arguments={"conversas": ids},
                summary=f"Excluir de vez {name} de {context.name}",
                preview=_preview(
                    [f"{c.title} (último uso em {c.updated_at:%d/%m/%Y})" for c in found]
                ),
            ),
        )


def calendar_connection(context, threshold, previous):
    connection = GoogleConnection.objects.filter(owner_id=context.owner_id).first()
    if connection is None or not connection.key:
        return
    blocked = connection.state == GoogleState.BLOCKED
    if not blocked and not gcalendar.is_degraded(connection):
        return
    bad = sum(bool(c.error) or c.is_stale for c in calendars())
    late = f"Sem leitura recente: {_count(bad, 'calendário', 'calendários')}." if bad else ""
    yield Observation(
        subject="conexao",
        title="Google Agenda suspenso" if blocked else "Google Agenda com falha na leitura",
        detail=f"{connection.error} {late}".strip(),
        level=2 if blocked else 1,
        urgency=4 if blocked else 3,
        impact=4 if blocked else 3,
        link="/agenda/calendarios",
    )


def notion_connection(context, threshold, previous):
    connection = NotionConnection.objects.filter(owner_id=context.owner_id).first()
    if connection is None or not connection.token:
        return
    blocked = connection.state == NotionState.BLOCKED
    if not blocked and not notion.is_degraded(connection):
        return
    bad = len(notion.late(context.owner_id))
    late = f"Sem leitura recente: {_count(bad, 'página de entrada', 'páginas de entrada')}."
    yield Observation(
        subject="conexao",
        title="Notion suspenso" if blocked else "Notion com falha na leitura",
        detail=f"{connection.error} {late if bad else ''}".strip(),
        level=2 if blocked else 1,
        urgency=4 if blocked else 3,
        impact=4 if blocked else 3,
        link="/notion",
    )


def mcp_servers(context, threshold, previous):
    for server in mcp.late(context.owner_id):
        blocked = server.state == McpState.BLOCKED
        yield Observation(
            subject=str(server.pk),
            title=f"Servidor MCP {'suspenso' if blocked else 'com falha'}: {server.name}",
            detail=server.error or "Sem leitura recente.",
            level=2 if blocked else 1,
            urgency=3,
            impact=3,
            link="/mcp",
        )


def schedule_conflicts(context, threshold, previous):
    """Só dentro do contexto. O que envolve dois deles aparece no resumo do dia, sem os nomes."""
    now = timezone.now()
    rows = between(now, now + timedelta(hours=threshold)).filter(context=context)[:MAX_ITEMS]
    if found := list(conflicts(rows)):
        lines = [
            f"{timezone.localtime(start):%d/%m às %H:%M}: {first} e {second}"
            for first, second, start, _ in found
        ]
        yield Observation(
            subject="conflitos",
            title=_count(len(found), "conflito de agenda", "conflitos de agenda"),
            detail="; ".join(_preview(lines)),
            items=sorted(f"{first.pk}:{second.pk}" for first, second, *_ in found),
            urgency=4,
            impact=3,
            link="/agenda",
        )


def upcoming_meetings(context, threshold, previous):
    """Só avisa quando há algo pendente sobre o assunto. Reunião sem pendência fica na agenda."""
    now = timezone.now()
    rows = between(now, now + timedelta(hours=threshold)).filter(
        context=context, starts_at__gt=now, all_day=False
    )
    for event in rows[:20]:
        related = Related(context, event.title, event.starts_at)
        pending = related.pending()
        if not pending:
            continue
        decisions = related.decisions()
        when = timezone.localtime(event.starts_at)
        parts = [f"Pendente: {'; '.join(_preview([row['text'] for row in pending]))}."]
        if decisions:
            parts.append(f"Última decisão: {decisions[0]['text']}.")
        action = None
        if block := focus_block(context, event):
            start, end = block
            name = f"Preparar: {event.title}"[:200]
            action = Action(
                tool=CREATE_EVENT,
                arguments={
                    "titulo": name,
                    "inicio": start.isoformat(),
                    "fim": end.isoformat(),
                    "local": "",
                },
                summary=f"Reservar {start:%d/%m das %H:%M} às {end:%H:%M} para preparar a reunião",
                preview=[
                    name,
                    f"{start:%d/%m/%Y %H:%M} até {end:%H:%M}",
                    "Livre na agenda deste contexto. Os outros não foram consultados.",
                ],
            )
        yield Observation(
            subject=str(event.pk),
            title=f"{event.title}, {when:%d/%m às %H:%M}, pede preparação",
            detail=" ".join(parts),
            items=sorted(row["key"] for row in pending),
            urgency=4,
            impact=3,
            relevance=4,
            link=f"/reunioes?contexto={context.slug}&compromisso={event.pk}",
            action=action,
        )


def github_connection(context, threshold, previous):
    connection = Connection.objects.filter(owner_id=context.owner_id).first()
    if connection is None or not connection.token:
        return
    blocked = connection.state == GithubState.BLOCKED
    if not blocked and not github.is_degraded(connection):
        return
    bad = sum(bool(r.error) or github.is_stale(r) for r in github.repositories())
    late = f"Sem leitura recente: {_count(bad, 'repositório', 'repositórios')}." if bad else ""
    yield Observation(
        subject="conexao",
        title="GitHub suspenso" if blocked else "GitHub com falha na leitura",
        detail=f"{connection.error} {late}".strip(),
        level=2 if blocked else 1,
        urgency=4 if blocked else 3,
        impact=4 if blocked else 3,
        link="/github",
    )


def failing_tests(context, threshold, previous):
    found: dict[Repository, list] = {}
    for check in github.failing().filter(context=context)[:MAX_ITEMS]:
        found.setdefault(check.repository, []).append(check)
    for repository, checks in found.items():
        places = [
            f"no pull request #{c.item.number}" if c.item else f"no ramo {c.branch}" for c in checks
        ]
        yield Observation(
            subject=str(repository.pk),
            title=f"Testes falharam em {repository.name}",
            detail="; ".join(
                _preview([f"{c.workflow} {place}" for c, place in zip(checks, places, strict=True)])
            ),
            items=sorted(str(c.run_id) for c in checks),
            urgency=4,
            impact=4,
            link="/github",
        )


def _github_items(context, found, subject, title, **weights):
    rows = list(found.filter(context=context)[:MAX_ITEMS])
    if rows:
        yield Observation(
            subject=subject,
            title=title(len(rows)),
            detail="; ".join(_preview([f"{r.repository.name} {r}" for r in rows])),
            items=sorted(f"{r.repository_id}#{r.number}" for r in rows),
            link="/github",
            **weights,
        )


def waiting_reviews(context, threshold, previous):
    return _github_items(
        context,
        github.reviews(),
        "revisoes",
        lambda n: _count(n, "pull request espera", "pull requests esperam") + " sua revisão",
        urgency=4,
        impact=3,
    )


def assigned_issues(context, threshold, previous):
    return _github_items(
        context,
        github.items().filter(kind=Kind.ISSUE, assigned=True),
        "atribuidas",
        lambda n: _count(n, "issue atribuída", "issues atribuídas") + " a você",
        urgency=3,
        impact=2,
    )


def idle_pulls(context, threshold, previous):
    limit = timezone.now() - timedelta(days=threshold)
    days = _count(threshold, "dia", "dias")
    return _github_items(
        context,
        github.items().filter(kind=Kind.PULL, mine=True, draft=False, updated_at__lt=limit),
        "parados",
        lambda n: (
            _count(n, "pull request seu parado", "pull requests seus parados")
            + f" há mais de {days}"
        ),
        urgency=2,
        impact=3,
    )


COLLECTORS = {
    c.key: c
    for c in [
        Collector(
            "disco",
            "Espaço em disco",
            "Avisa acima do limite. A partir de 95% o aviso é crítico e ignora o silêncio.",
            disk,
            threshold=85,
            unit="% de uso",
            system=True,
        ),
        Collector(
            "memoria",
            "Memória do servidor",
            "Avisa quando a memória em uso passa do limite.",
            memory,
            threshold=90,
            unit="% de uso",
            system=True,
        ),
        Collector(
            "custo-ia",
            "Gasto de IA",
            "Avisa perto do teto mensal e quando ele é atingido.",
            ai_cost,
            threshold=80,
            unit="% do teto",
            system=True,
        ),
        Collector(
            "saldo-ia",
            "Saldo dos provedores de IA",
            "Avisa quando um provedor recusa chamadas por falta de saldo ou limite do plano.",
            ai_balance,
            system=True,
        ),
        Collector(
            "tarefas-atrasadas",
            "Tarefas atrasadas",
            "Avisa quando uma tarefa passa do prazo e prepara um novo prazo.",
            overdue_tasks,
        ),
        Collector(
            "tarefas-paradas",
            "Tarefas sem atualização",
            "Inclui no resumo as tarefas em aberto que ninguém atualiza.",
            idle_tasks,
            threshold=5,
            unit="dias",
            maximum=365,
        ),
        Collector(
            "conversas-antigas",
            "Retenção de conversas",
            "Propõe excluir conversas além do prazo definido em cada contexto.",
            old_conversations,
        ),
        Collector(
            "agenda-conflitos",
            "Conflitos de agenda",
            "Avisa quando dois compromissos próximos de um contexto ocupam o mesmo horário.",
            schedule_conflicts,
            threshold=24,
            unit="horas",
            maximum=168,
        ),
        Collector(
            "agenda-reunioes",
            "Reuniões que pedem preparação",
            "Avisa quando uma reunião próxima tem pendências ligadas e sugere um horário livre "
            "para se preparar.",
            upcoming_meetings,
            threshold=24,
            unit="horas",
            maximum=168,
        ),
        Collector(
            "agenda-conexao",
            "Conexão com o Google Agenda",
            "Avisa quando a chave deixa de valer ou a leitura dos calendários falha.",
            calendar_connection,
            system=True,
        ),
        Collector(
            "notion-conexao",
            "Conexão com o Notion",
            "Avisa quando o token deixa de valer ou a leitura das páginas falha.",
            notion_connection,
            system=True,
        ),
        Collector(
            "mcp-conexao",
            "Servidores MCP",
            "Avisa quando um servidor recusa o acesso ou para de responder.",
            mcp_servers,
            system=True,
        ),
        Collector(
            "github-conexao",
            "Conexão com o GitHub",
            "Avisa quando o token deixa de valer ou a leitura dos repositórios falha.",
            github_connection,
            system=True,
        ),
        Collector(
            "github-testes",
            "Testes com falha no GitHub",
            "Avisa quando o GitHub Actions falha no ramo principal ou em um pull request seu.",
            failing_tests,
        ),
        Collector(
            "github-revisoes",
            "Revisões pedidas a você",
            "Avisa quando um pull request espera a sua revisão.",
            waiting_reviews,
        ),
        Collector(
            "github-issues",
            "Issues atribuídas a você",
            "Inclui no resumo as issues em aberto que foram atribuídas a você.",
            assigned_issues,
        ),
        Collector(
            "github-parados",
            "Pull requests parados",
            "Inclui no resumo os seus pull requests que ninguém atualiza.",
            idle_pulls,
            threshold=5,
            unit="dias",
            maximum=365,
        ),
    ]
}
