from collections.abc import Iterable, Iterator
from datetime import datetime
from itertools import combinations

from apps.agenda.models import Event

CREATE = "agenda.criar"
RESCHEDULE = "agenda.remarcar"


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


def reschedule(context, arguments) -> str:
    """Muda só o compromisso que o dono viu. Se ele mudou ou sumiu, nada acontece."""
    event = (
        Event.objects.select_for_update()
        .filter(pk=arguments["compromisso"], context=context, calendar=None)
        .first()
    )
    if event is None:
        return "Nada foi alterado: o compromisso não existe mais."
    seen = (arguments["era"], arguments["era_ate"])
    if (event.starts_at.isoformat(), event.ends_at.isoformat()) != seen:
        return "Nada foi alterado: o horário do compromisso já era outro."
    event.starts_at = datetime.fromisoformat(arguments["inicio"])
    event.ends_at = datetime.fromisoformat(arguments["fim"])
    event.save(update_fields=["starts_at", "ends_at", "updated_at"])
    return f"Compromisso remarcado: {event.title}."
