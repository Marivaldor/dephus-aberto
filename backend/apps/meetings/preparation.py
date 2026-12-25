"""O que já existe sobre o assunto de uma reunião. Regras fixas, sem IA, calculado na hora: o que
for excluído ou perder a permissão some daqui também."""

from datetime import datetime, timedelta

from django.utils import timezone

from apps.agenda.models import between
from apps.core.text import plain, words
from apps.github import services as github
from apps.knowledge import services as knowledge
from apps.meetings.models import Kind, approved_items, visible
from apps.memory.models import Kind as MemoryKind
from apps.memory.models import MemoryItem
from apps.todo.models import Task

LIMIT = 10
FOCUS = timedelta(minutes=30)
DAY_START, DAY_END = 7, 20


class Related:
    """Dados do mesmo contexto ligados pelo título. `pk` tira a própria reunião da conta."""

    def __init__(self, context, title: str, before: datetime, pk=None):
        self.context, self.title, self.before, self.pk = context, title, before, pk
        self.subject = words(title)
        # Sem nenhuma palavra própria ("Reunião semanal"), só vale a mesma série, pelo título.
        self.same = plain(title).strip()

    def about(self, text: str) -> bool:
        return bool(self.subject & words(text))

    def _items(self) -> list:
        found = approved_items().filter(context=self.context, meeting__starts_at__lt=self.before)
        found = found.exclude(meeting=self.pk).order_by("-meeting__starts_at", "line")[:500]
        return [
            i
            for i in found
            if self.about(f"{i.meeting.title} {i.text}")
            or plain(i.meeting.title).strip() == self.same
        ]

    def meetings(self) -> list:
        found = visible().filter(context=self.context, starts_at__lt=self.before)
        rows = found.exclude(pk=self.pk)[:200]
        return [m for m in rows if self.about(m.title) or plain(m.title).strip() == self.same]

    def decisions(self) -> list[dict]:
        rows = [
            {"text": i.text, "date": _day(i.meeting.starts_at), "link": f"/reunioes/{i.meeting_id}"}
            for i in self._items()
            if i.kind == Kind.DECISION and not i.memory_id
        ]
        memories = MemoryItem.objects.usable().filter(
            context=self.context, kind=MemoryKind.DECISION
        )
        rows += [
            {
                "text": m.text,
                "date": _day(m.created_at),
                "link": f"/memorias?contexto={self.context.slug}",
            }
            for m in memories.order_by("-created_at")[:200]
            if self.about(m.text)
        ]
        return sorted(rows, key=lambda row: row["date"], reverse=True)[:LIMIT]

    def pending(self) -> list[dict]:
        """O que ficou por fazer: tarefas em aberto e pendências que não viraram tarefa."""
        tasks = Task.objects.filter(context=self.context, done_at=None)
        items = [i for i in self._items() if i.kind == Kind.PENDING]
        linked = {i.task_id for i in items if i.task_id}
        rows = [
            {
                "key": f"tarefa:{t.pk}",
                "text": t.title,
                "responsible": t.responsible,
                "due_date": t.due_date and t.due_date.isoformat(),
                "link": f"/tarefas?contexto={self.context.slug}",
            }
            for t in tasks[:500]
            if t.pk in linked or self.about(t.title)
        ]
        rows += [
            {
                "key": f"ata:{i.pk}",
                "text": i.text,
                "responsible": i.responsible,
                "due_date": i.due_date and i.due_date.isoformat(),
                "link": f"/reunioes/{i.meeting_id}",
            }
            for i in items
            if i.task_id is None
        ]
        return rows[:LIMIT]

    def questions(self) -> list[dict]:
        return [
            {"text": i.text, "date": _day(i.meeting.starts_at), "link": f"/reunioes/{i.meeting_id}"}
            for i in self._items()
            if i.kind in (Kind.QUESTION, Kind.PROPOSAL)
        ][:LIMIT]

    def documents(self, own=None) -> list[dict]:
        """Arquivos e páginas em que a busca encontrou o assunto, sem repetir."""
        rows: dict = {}
        for found in knowledge.search(self.context, self.title, chat=True)[0]:
            document = found.chunk.document
            if document.pk != own and document.pk not in rows:
                rows[document.pk] = {"text": document.name, "link": f"/arquivos/{document.pk}"}
        return list(rows.values())[:LIMIT]

    def projects(self) -> list[dict]:
        found = github.items().filter(context=self.context)[:300]
        return [{"text": str(i), "link": i.url} for i in found if self.about(i.title)][:LIMIT]


def _day(moment: datetime) -> str:
    return timezone.localtime(moment).date().isoformat()


def prepare(meeting) -> dict:
    related = Related(meeting.context, meeting.title, meeting.starts_at, meeting.pk)
    pending, questions = related.pending(), related.questions()
    known = {plain(text) for text in meeting.agenda}
    ideas = [f"Rever: {row['text']}" for row in pending] + [
        f"Decidir: {row['text']}" for row in questions
    ]
    return {
        "previous": [
            {"text": m.title, "date": _day(m.starts_at), "link": f"/reunioes/{m.pk}"}
            for m in related.meetings()[:5]
        ],
        "decisions": related.decisions(),
        "pending": pending,
        "questions": questions,
        "documents": related.documents(meeting.document_id),
        "projects": related.projects(),
        "suggested_agenda": [t[:300] for t in ideas if plain(t[:300]) not in known][:LIMIT],
    }


def focus_block(context, event) -> tuple[datetime, datetime] | None:
    """O último intervalo livre de 30 minutos antes da reunião, em horário comercial. Só enxerga
    a agenda deste contexto."""
    now = timezone.now()
    taken = [(e.starts_at, e.ends_at) for e in between(now, event.starts_at) if e.busy]
    end = timezone.localtime(event.starts_at).replace(second=0, microsecond=0)
    while end - FOCUS > now:
        start = end - FOCUS
        same_day = start.date() == end.date()  # sem isso, 23h45 a 0h15 pareceria horário comercial
        inside = same_day and start.hour >= DAY_START and (end.hour, end.minute) <= (DAY_END, 0)
        if inside and start.weekday() < 5 and not any(a < end and b > start for a, b in taken):
            return start, end
        end -= timedelta(minutes=15)
    return None
