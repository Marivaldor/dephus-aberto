"""Resumo do dia por regras fixas, sem IA. Só lê: nunca cria compromisso nem muda tarefa."""

import logging
import re
import unicodedata
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.agenda.models import between, calendars
from apps.agenda.services import conflicts
from apps.briefing.models import Briefing, BriefingItem, BriefingSettings, Nature, Section
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import data_scope
from apps.github import services as github
from apps.github.models import Item
from apps.heartbeat.models import HeartbeatRun, Outcome, Signal
from apps.memory.models import Kind as MemoryKind
from apps.memory.models import MemoryItem
from apps.notifications import services as notifications
from apps.notifications.models import Kind
from apps.policy import gate
from apps.policy.models import ActionRequest, Status
from apps.todo.models import Task

logger = logging.getLogger(__name__)

SOURCE = "resumo-diario"
MAX_ITEMS = 20
MIN_FREE = timedelta(minutes=30)
MIN_FOCUS, MAX_FOCUS = timedelta(minutes=60), timedelta(minutes=90)
FOCUS_BLOCKS = 3
# Situações que já aparecem, com mais detalhe, em outra seção.
COVERED = ["agenda-conflitos", "github-testes", "github-revisoes", "github-issues"]
RECENT = timedelta(days=7)
SOURCES = {
    "agenda": "Agenda do Dephus",
    "tarefas": "Tarefas",
    "aprovacoes": "Aprovações",
    "decisoes": "Decisões nas memórias",
    "monitoramento": "Monitoramento",
    "github": "GitHub",
}
# Palavras comuns demais para ligar uma reunião a uma tarefa.
COMMON = set(
    "reuniao alinhamento semanal mensal diaria projeto sobre para com como mais cliente equipe "
    "time tarefa revisar fazer enviar verificar validar preparar definir hoje amanha".split()
)


def get_settings(owner_id) -> BriefingSettings:
    found = BriefingSettings.objects.filter(owner_id=owner_id).first()
    return found or BriefingSettings(owner_id=owner_id)


def _hour(moment: datetime) -> str:
    return f"{timezone.localtime(moment):%H:%M}"


def _words(text: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"\w{4,}", plain) if w not in COMMON}


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


class _Day:
    """O que foi lido e a situação de cada fonte."""

    def __init__(self, owner_id, preferences: BriefingSettings):
        self.now = timezone.localtime()
        self.date = self.now.date()
        midnight = timezone.make_aware(datetime.combine(self.date, time.min))
        self.start, self.end = midnight, midnight + timedelta(days=1)
        self.preferences = preferences
        self.items: list[BriefingItem] = []
        self.sources: list[dict] = []
        self.free: list[tuple[datetime, datetime]] = []
        self.owner_id = owner_id
        self.data: dict[str, list | None] = {}

    def read(self, key: str, query) -> None:
        """Uma fonte que falha vira lacuna declarada e não derruba as demais."""
        state, detail = "ok", ""
        try:
            with transaction.atomic():
                self.data[key] = list(query())
            if not self.data[key]:
                state = "vazia"
        except Exception:
            logger.exception("Fonte indisponível no resumo: %s", key)
            self.data[key], state = None, "indisponivel"
            detail = "Não foi possível ler agora. O resumo pode estar incompleto."
        self.sources.append(
            {
                "key": key,
                "label": SOURCES[key],
                "state": state,
                "detail": detail,
                "read_at": self.now.isoformat(),
            }
        )

    def get(self, key: str) -> list:
        return self.data[key] or []

    def add(self, section: Section, origin, title: str, **fields) -> None:
        self.items.append(
            BriefingItem(
                owner_id=self.owner_id,
                context_id=origin.context_id,
                section=section,
                title=title[:300],
                position=len(self.items),
                **fields,
            )
        )


def _conflicts(day: _Day) -> None:
    for first, second, start, end in conflicts(day.get("agenda")):
        when = f"Das {_hour(start)} às {_hour(end)}."
        if first.context_id == second.context_id:
            title = f"{first.title} e {second.title} acontecem ao mesmo tempo"
            day.add(Section.CONFLICT, first, title, detail=when, link="/agenda")
            continue
        # Cada contexto vê só o próprio compromisso. O nome do outro não atravessa a fronteira.
        for mine, other in ((first, second), (second, first)):
            title = f"{mine.title} coincide com um compromisso de {other.context.name}"
            day.add(Section.CONFLICT, mine, title, detail=when, link="/agenda")


def _related(day: _Day, event) -> list[dict]:
    words = _words(event.title)
    tasks = [
        {"text": f"Tarefa: {t.title}", "link": f"/tarefas?contexto={event.context.slug}"}
        for t in day.get("tarefas")
        if t.context_id == event.context_id and words & _words(t.title)
    ]
    decisions = [
        {
            "text": f"Decisão de {timezone.localtime(m.created_at):%d/%m/%Y}: {m.text}",
            "link": f"/memorias?contexto={event.context.slug}",
        }
        for m in day.get("decisoes")
        if m.context_id == event.context_id and words & _words(m.text)
    ]
    return tasks[:3] + decisions[:3]


def _meetings(day: _Day) -> None:
    for event in day.get("agenda"):
        related = _related(day, event)
        parts = [event.context.name, event.location]
        if not event.confirmed:
            parts.append("a confirmar")
        if related:
            parts.append("pede preparação")
        hours = f"{_hour(event.starts_at)} às {_hour(event.ends_at)}"
        day.add(
            Section.MEETING,
            event,
            f"{'Dia inteiro' if event.all_day else hours}: {event.title}",
            detail=", ".join(filter(None, parts))[:500],
            link="/agenda",
            related=related,
        )


def _tasks(day: _Day) -> None:
    actions, pending = [], []
    for task in day.get("tarefas"):
        (actions if task.due_date and task.due_date <= day.date else pending).append(task)
    for section, tasks in ((Section.ACTION, actions), (Section.PENDING, pending)):
        shown = 0
        for task in tasks:
            gaps = []
            if not task.responsible:
                gaps.append("sem responsável")
            if not task.due_date:
                gaps.append("sem prazo")
            if section == Section.PENDING and not gaps:
                continue
            if shown == MAX_ITEMS:
                break
            shown += 1
            due = ""
            if task.due_date:
                late = task.due_date < day.date
                due = f"{'atrasada desde' if late else 'prazo'} {task.due_date:%d/%m/%Y}"
            detail = ", ".join(filter(None, [task.context.name, due, *gaps]))
            link = f"/tarefas?contexto={task.context.slug}"
            day.add(section, task, task.title, detail=detail, link=link)


def _others(day: _Day) -> None:
    for request in day.get("aprovacoes")[:MAX_ITEMS]:
        detail = f"{request.context.name}, aguarda a sua aprovação"
        day.add(Section.ACTION, request, request.summary, detail=detail, link="/aprovacoes")
    for signal in day.get("monitoramento")[:MAX_ITEMS]:
        detail = f"{signal.context.name}. {signal.detail}".strip()[:500]
        day.add(Section.ALERT, signal, signal.title, detail=detail, link="/monitoramento")
    recent = [m for m in day.get("decisoes") if m.created_at >= day.now - RECENT]
    for memory in recent[:MAX_ITEMS]:
        when = f"{memory.context.name}, {timezone.localtime(memory.created_at):%d/%m/%Y}"
        link = f"/memorias?contexto={memory.context.slug}"
        day.add(Section.DECISION, memory, memory.text, detail=when, link=link)


def _projects(day: _Day) -> None:
    for found in day.get("github")[:MAX_ITEMS]:
        if isinstance(found, Item):
            why = "espera sua revisão" if found.review else "atribuída a você"
            title = str(found)
        else:
            place = f"no pull request #{found.item.number}" if found.item else f"em {found.branch}"
            title, why = f"{found.workflow} falhou {place}", "testes com falha"
        detail = f"{found.context.name}, {found.repository.name}, {why}"
        day.add(Section.PROJECT, found, title, detail=detail, link="/github")


def _free_time(day: _Day) -> None:
    """Sem a agenda não há como afirmar que um horário está livre."""
    if day.data["agenda"] is None:
        return
    start = timezone.make_aware(datetime.combine(day.date, day.preferences.work_start))
    end = timezone.make_aware(datetime.combine(day.date, day.preferences.work_end))
    cursor = max(start, day.now.replace(second=0, microsecond=0))
    for event in filter(lambda e: e.busy, day.get("agenda")):
        if event.starts_at - cursor >= MIN_FREE and event.starts_at <= end:
            day.free.append((cursor, event.starts_at))
        cursor = max(cursor, event.ends_at)
    if end - cursor >= MIN_FREE:
        day.free.append((cursor, end))


def _focus(day: _Day) -> None:
    waiting = [
        t
        for t in day.get("tarefas")
        if t.due_date and t.context.autonomy_level > AutonomyLevel.OBSERVER
    ]
    slots = [(a, min(b, a + MAX_FOCUS)) for a, b in day.free if b - a >= MIN_FOCUS]
    for (start, end), task in zip(slots[:FOCUS_BLOCKS], waiting, strict=False):
        day.add(
            Section.FOCUS,
            task,
            f"{_hour(start)} às {_hour(end)}: {task.title}",
            detail=f"{task.context.name}, prazo {task.due_date:%d/%m/%Y}",
            link=f"/tarefas?contexto={task.context.slug}",
            nature=Nature.SUGGESTED,
        )


def _staleness(day: _Day) -> None:
    """Sem rodada recente, "nenhuma situação em aberto" não quer dizer que está tudo bem."""
    source = next(s for s in day.sources if s["key"] == "monitoramento")
    run = HeartbeatRun.objects.first()
    limit = timedelta(seconds=max(3 * settings.HEARTBEAT_SECONDS, 900))
    if source["state"] != "indisponivel" and (not run or day.now - run.created_at > limit):
        source["state"] = "desatualizada"
        last = f"{timezone.localtime(run.created_at):%d/%m/%Y %H:%M}" if run else "nenhuma"
        source["detail"] = f"Última verificação: {last}."
    elif run:
        source["read_at"] = run.created_at.isoformat()


def _agenda_age(day: _Day) -> None:
    """Com um calendário externo atrasado, um horário livre pode já não estar."""
    source = next(s for s in day.sources if s["key"] == "agenda")
    rows = list(calendars())
    if source["state"] == "indisponivel" or not rows:
        return
    source["label"] = "Agenda do Dephus e calendários externos"
    if times := [c.synced_at for c in rows if c.synced_at]:
        source["read_at"] = min(times).isoformat()
    late = [c for c in rows if c.is_stale or c.error or not c.synced_at]
    if late:  # o nome fica fora: a lista de fontes não pertence a um contexto
        source["state"] = "desatualizada"
        source["detail"] = "Sem leitura recente: " + _count(
            len(late), "calendário externo.", "calendários externos."
        )
    elif any(c.gaps for c in rows):
        source["detail"] = "Alguns dados não puderam ser lidos. Veja Calendários externos."


def _github_age(day: _Day) -> None:
    """Cópia antiga ou incompleta: "nada pendente" não quer dizer que o GitHub está em dia."""
    source = next(s for s in day.sources if s["key"] == "github")
    if source["state"] == "indisponivel":
        return
    rows = list(github.repositories())
    if times := [r.synced_at for r in rows if r.synced_at]:
        source["read_at"] = min(times).isoformat()
    late = [r for r in rows if github.is_stale(r) or r.error or not r.synced_at]
    if late:  # o nome fica fora: a lista de fontes não pertence a um contexto
        source["state"] = "desatualizada"
        source["detail"] = "Sem leitura recente: " + _count(
            len(late), "repositório.", "repositórios."
        )
    elif any(r.gaps for r in rows):
        source["detail"] = "Alguns dados não puderam ser lidos. Veja a tela do GitHub."


def _agenda(day: _Day):
    return between(day.start, day.end).select_related("context")


def _open_tasks(day: _Day):
    return Task.objects.filter(done_at=None).select_related("context")


def _approvals(day: _Day):
    found = ActionRequest.objects.filter(status=Status.PENDING, expires_at__gt=day.now)
    return found.select_related("context")


def _decisions(day: _Day):
    found = MemoryItem.objects.usable().filter(kind=MemoryKind.DECISION)
    return found.select_related("context").order_by("-created_at")[:200]


def _signals(day: _Day):
    # Tarefas já aparecem com nome e prazo nas outras seções.
    found = Signal.objects.filter(resolved_at=None, outcome__gte=Outcome.SUMMARY)
    found = found.exclude(collector__startswith="tarefas-").select_related("context")
    return found.exclude(collector__in=COVERED)


def _github(day: _Day):
    assigned = github.items().filter(kind="issue", assigned=True)
    return [*github.failing(), *github.reviews(), *sorted(assigned, key=github.priority)]


READERS = {
    "agenda": _agenda,
    "tarefas": _open_tasks,
    "aprovacoes": _approvals,
    "decisoes": _decisions,
    "monitoramento": _signals,
    "github": _github,
}


def generate(owner_id) -> Briefing:
    """Gera ou atualiza o resumo de hoje. Chame dentro do escopo do dono."""
    day = _Day(owner_id, get_settings(owner_id))
    Briefing.objects.get_or_create(owner_id=owner_id, date=day.date)
    # A trava faz duas gerações simultâneas virarem uma depois da outra, sem itens em dobro.
    briefing = Briefing.objects.select_for_update().get(owner_id=owner_id, date=day.date)
    readers = dict(READERS)
    if not github.repositories().exists():  # fonte que o dono não usa não é lacuna
        del readers["github"]
    for key, reader in readers.items():
        day.read(key, lambda reader=reader: reader(day))
    _staleness(day)
    _agenda_age(day)
    if "github" in readers:
        _github_age(day)
        _projects(day)
    _conflicts(day)
    _tasks(day)
    _meetings(day)
    _others(day)
    _free_time(day)
    _focus(day)
    briefing.items.all().delete()
    for item in day.items:
        item.briefing = briefing
    BriefingItem.objects.bulk_create(day.items)
    briefing.generated_at, briefing.sources = day.now, day.sources
    briefing.free = [[a.isoformat(), b.isoformat()] for a, b in day.free]
    briefing.save()
    Briefing.objects.filter(owner_id=owner_id, date__lt=day.date).delete()
    return briefing


def forget_repository(sender, instance, **kwargs) -> None:
    """O repositório saiu do Dephus: os títulos dele saem do resumo. A próxima geração traz de
    volta os dos outros repositórios do contexto."""
    BriefingItem.objects.filter(context=instance.context_id, section=Section.PROJECT).delete()


def forget_calendar(sender, instance, **kwargs) -> None:
    sections = [Section.MEETING, Section.CONFLICT]
    BriefingItem.objects.filter(context=instance.context_id, section__in=sections).delete()


def run_scheduled(owner_id) -> bool:
    """Gera e avisa uma única vez por dia, mesmo com repetição da tarefa ou reinício do worker."""
    with data_scope(owner_id):
        preferences, now = get_settings(owner_id), timezone.localtime()
        if not preferences.enabled or now.time() < preferences.time or gate.is_stopped(owner_id):
            return False
        today = Briefing.objects.filter(owner_id=owner_id, date=now.date())
        if today.exclude(scheduled_at=None).exists():
            return False
        briefing = generate(owner_id)
        if briefing.scheduled_at:  # outra execução terminou enquanto esta esperava a trava
            return False
        briefing.scheduled_at = now
        briefing.save(update_fields=["scheduled_at"])
        counts = {s: briefing.items.filter(section=s).count() for s in Section}
        parts = [
            _count(counts[Section.ACTION], "item exige ação hoje", "itens exigem ação hoje"),
            _count(counts[Section.MEETING], "compromisso", "compromissos"),
            _count(counts[Section.CONFLICT], "conflito", "conflitos"),
        ]
        notifications.notify(
            Context.objects.filter(owner_id=owner_id).first(),
            kind=Kind.INFO,
            title="Resumo do dia pronto",
            body=", ".join(parts) + ".",
            link="/inicio",
            source=SOURCE,
        )
    return True
