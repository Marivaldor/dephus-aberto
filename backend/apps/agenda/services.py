from collections.abc import Iterable, Iterator
from datetime import datetime
from itertools import combinations

from apps.agenda.models import Event

CREATE = "agenda.criar"


def create(context, arguments) -> str:
    event = Event.objects.create(
        owner_id=context.owner_id,
        context=context,
        title=arguments["titulo"],
        starts_at=datetime.fromisoformat(arguments["inicio"]),
        ends_at=datetime.fromisoformat(arguments["fim"]),
        location=arguments["local"],
    )
    return f"Compromisso criado: {event.title}."


def conflicts(events: Iterable[Event]) -> Iterator[tuple[Event, Event, datetime, datetime]]:
    """Pares que disputam o mesmo horário, com o trecho em comum. Não contam os de dia inteiro, os
    que não ocupam a agenda e as cópias de um mesmo convite em dois calendários."""
    for first, second in combinations([e for e in events if e.busy and not e.all_day], 2):
        start, end = max(first.starts_at, second.starts_at), min(first.ends_at, second.ends_at)
        copies = first.uid and first.uid == second.uid and first.starts_at == second.starts_at
        if start < end and not copies:
            yield first, second, start, end
