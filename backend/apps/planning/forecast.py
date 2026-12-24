"""Cálculos do plano, sem IA e sem gravar nada: atraso, conflitos e blocos de trabalho."""

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from apps.planning.document import Document, Invalid, Item, in_order

DAY = timedelta(days=1)
PRIORITY = {"alta": 0, "media": 1, "baixa": 2}
SHIFTS = ((time(9), time(12)), (time(13), time(18)))
WINDOW_DAYS = 10  # dias úteis à frente ao propor blocos
LONGEST = timedelta(hours=2)
SHORTEST = timedelta(minutes=30)


def is_workday(day: date) -> bool:
    return day.weekday() < 5


def shift(day: date, workdays: int) -> date:
    """Avança dias úteis, sem considerar feriados."""
    for _ in range(workdays):
        day += DAY
        while not is_workday(day):
            day += DAY
    return day


def distance(start: date, end: date) -> int:
    count = 0
    while start < end:
        start += DAY
        count += is_workday(start)
    return count


@dataclass
class Forecast:
    changes: list[dict] = field(default_factory=list)
    unknown: list[dict] = field(default_factory=list)
    finish: tuple[date | None, date | None] = (None, None)


def _line(document: Document, item: Item, **extra) -> dict:
    stage = next(s.title for s in document.stages if s.id == item.stage)
    return {
        "id": item.id,
        "title": item.title,
        "stage": stage,
        "responsible": item.responsible,
        **extra,
    }


def delay(document: Document, done: set[str], target: str, workdays: int) -> Forecast:
    """O que muda se uma etapa ou atividade atrasar. Datas em branco continuam em branco."""
    moved = {i.id for i in document.items if target in (i.id, i.stage) and i.id not in done}
    if not moved:
        raise Invalid("Não há atividade em aberto para adiar aqui.")
    names = {i.id: i.title for i in document.items}
    result = Forecast()
    affected: set[str] = set()
    ends: dict[str, date | None] = {}  # quando quem depende pode começar a contar
    for item in in_order(document):
        start, due = item.start, item.due
        before = [key for key in item.after if key in affected]
        known = [ends[key] for key in item.after if ends[key]]
        limit = max(known, default=None)
        cause = ""
        if item.id in done:
            ends[item.id] = None
            continue
        if item.id in moved:
            cause = "adiada por você"
            start, due = (day and shift(day, workdays) for day in (start, due))
        if before and limit:
            earliest = shift(limit, 1)
            if start and start < earliest:
                gap = distance(start, earliest)
                start, due = earliest, due and shift(due, gap)
            elif due and not start:
                length = math.ceil((item.hours or 0) / document.capacity) or 1
                due = max(due, shift(earliest, length - 1))
        if not cause and before:
            cause = "depende de " + ", ".join(names[key] for key in before)
        if (start, due) != (item.start, item.due):
            affected.add(item.id)
            result.changes.append(
                _line(
                    document,
                    item,
                    start={"from": item.start, "to": start},
                    due={"from": item.due, "to": due},
                    cause=cause,
                )
            )
        elif cause and (not due or (before and not limit)):
            affected.add(item.id)
            result.unknown.append(_line(document, item, cause=cause))
        ends[item.id] = due or max([day for day in (start, limit) if day], default=None)
    old = [i.due for i in document.items if i.due]
    new = {line["id"]: line["due"]["to"] for line in result.changes}
    latest = [new.get(i.id) or i.due for i in document.items if i.due]
    result.finish = (max(old, default=None), max(latest, default=None))
    return result


def problems(document: Document, done: set[str], today: date) -> list[str]:
    items = {item.id: item for item in document.items}
    found = []
    for item in document.items:
        if item.id in done:
            continue
        if item.due and item.due < today:
            found.append(f"{item.title} está atrasada desde {item.due:%d/%m/%Y}.")
        begins = item.start or item.due
        for key in item.after:
            previous = items[key]
            if key not in done and begins and previous.due and begins <= previous.due:
                found.append(f"{item.title} começa antes de {previous.title} terminar.")
    return found


def _free(start: datetime, end: datetime, busy: list[tuple[datetime, datetime]]):
    for taken_from, taken_to in busy:
        if taken_to <= start or taken_from >= end:
            continue
        if taken_from > start:
            yield start, taken_from
        start = max(start, taken_to)
    if start < end:
        yield start, end


def work_blocks(document: Document, done, scheduled: dict[str, float], busy, now) -> dict:
    """Propõe horários para as atividades com estimativa, nos espaços livres da agenda.

    `scheduled` são as horas que já viraram compromisso. `busy` vem ordenado por início."""
    order = {item.id: position for position, item in enumerate(in_order(document))}
    queue = [i for i in document.items if i.id not in done]
    queue.sort(key=lambda i: (PRIORITY[i.priority], i.due or date.max, order[i.id]))
    left = {i.id: timedelta(hours=i.hours - scheduled.get(i.id, 0)) for i in queue if i.hours}
    left = {key: value for key, value in left.items() if value >= SHORTEST}
    no_estimate = [i.title for i in queue if not i.hours]
    finished_at: dict[str, datetime] = {}
    blocks = []

    def ready(item: Item, moment: datetime) -> bool:
        if item.id not in left or (item.start and item.start > moment.date()):
            return False
        # Uma dependência só libera quando está feita ou já cabe inteira antes deste horário.
        return all(k in done or (k in finished_at and finished_at[k] <= moment) for k in item.after)

    day, days = timezone.localdate(now), 0
    while days < WINDOW_DAYS and left:
        if not is_workday(day):
            day += DAY
            continue
        budget = timedelta(hours=document.capacity)
        for opens, closes in SHIFTS:
            zone = timezone.get_current_timezone()
            begin = max(datetime.combine(day, opens, zone), _round_up(now))
            for start, end in _free(begin, datetime.combine(day, closes, zone), busy):
                while budget >= SHORTEST and end - start >= SHORTEST:
                    item = next((i for i in queue if ready(i, start)), None)
                    if item is None:
                        break
                    size = min(LONGEST, end - start, budget, left[item.id])
                    blocks.append(_line(document, item, starts_at=start, ends_at=start + size))
                    start, budget = start + size, budget - size
                    left[item.id] -= size
                    if left[item.id] < SHORTEST:
                        del left[item.id]
                        finished_at[item.id] = start
        day, days = day + DAY, days + 1
    late = [
        i.title
        for i in queue
        if i.due and i.hours and (i.id in left or _ends(finished_at, i) > i.due)
    ]
    unplaced = [i.title for i in queue if i.id in left]
    return {"blocks": blocks, "no_estimate": no_estimate, "late": late, "unplaced": unplaced}


def _ends(finished_at, item) -> date:
    moment = finished_at.get(item.id)
    return timezone.localdate(moment) if moment else date.min


def _round_up(moment: datetime) -> datetime:
    """Próxima meia hora cheia."""
    moment = timezone.localtime(moment).replace(second=0, microsecond=0) + timedelta(minutes=29)
    return moment - timedelta(minutes=moment.minute % 30)
