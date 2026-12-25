"""Remarcar um compromisso sem adivinhar. O modelo informa o compromisso e os dias; o horário só
vale se o dono o disse. O que ficou em aberto vira uma lista de opções, montada aqui."""

import re
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from apps.agenda.models import Event, between, visible
from apps.core.text import plain

MAX_OPTIONS = 6
SLOTS = 4  # horários livres sugeridos por dia
AHEAD = timedelta(days=90)
_NUMBERS = {
    word: number
    for number, word in enumerate(
        "uma duas tres quatro cinco seis sete oito nove dez onze doze".split(), 1
    )
}
_HOUR = rf"(\d{{1,2}}|{'|'.join(_NUMBERS)})"
_SPOKEN = re.compile(
    rf"\b(?:(as|a|pras|das|ate|umas|para as|pelas)\s+)?{_HOUR}"
    r"(?:\s*(?:h|:)\s*(\d{2})\b|\s*(h)\b|\s+(horas?)\b)?"
    r"(?:\s+e\s+(meia|quinze|trinta|\d{2}))?"
    r"(?:\s+(?:da|de)\s+(manha|tarde|noite|madrugada))?"
)
_PERIODS = {"manha": (8, 12), "tarde": (13, 18), "noite": (18, 22)}
_COMMON = set("reuniao compromisso encontro com para dos das uma que minha meu sobre".split())


def spoken_times(text: str) -> dict[time, set[time]]:
    """Horários ditos, cada um com os sentidos possíveis. "Às 3" pode ser 3h ou 15h."""
    text, found = plain(text), {}
    for match in _SPOKEN.finditer(text):
        before, hour, minutes, letter, word, extra, period = match.groups()
        if not (minutes or letter or word or period or before):
            continue  # um número solto, como em "2 pessoas"
        if before == "a" and not (minutes or letter or word or period):
            continue
        hour = _NUMBERS.get(hour) or int(hour)
        minute = int(minutes or {"meia": 30, "quinze": 15, "trinta": 30}.get(extra, extra or 0))
        if hour > 23 or minute > 59:
            continue
        if period in ("tarde", "noite") and hour < 12:
            hour += 12
        elif period == "noite" and hour == 12:
            hour = 0
        meanings = {time(hour, minute)}
        if not period and 1 <= hour <= 6:
            meanings.add(time(hour + 12, minute))
        for meaning in meanings:
            found.setdefault(meaning, set()).update(meanings)
    if re.search(r"\bmeio[ -]dia\b", text):
        minute = 30 if re.search(r"\bmeio[ -]dia e meia\b", text) else 0
        found[time(12, minute)] = {time(12, minute)}
    return found


def matching(context, words: str) -> tuple[list[Event], bool]:
    """Compromissos futuros com todas as palavras no título, e se há algum só de fora."""
    wanted = [w for w in re.findall(r"\w{3,}", plain(words)) if w not in _COMMON]
    now = timezone.now()
    rows = visible().filter(
        Q(context=context), all_day=False, ends_at__gt=now, starts_at__lt=now + AHEAD
    )
    found = [event for event in rows if all(word in plain(event.title) for word in wanted)]
    local = [event for event in found if event.calendar_id is None]
    return local, bool(found) and not local


def is_free(event: Event, start: datetime, end: datetime) -> bool:
    taken = between(start, end).filter(context_id=event.context_id, busy=True, all_day=False)
    return not taken.exclude(pk=event.pk).exists()


def _slots(event: Event, day: date, text: str) -> list[datetime]:
    """Horários livres do dia, dentro do período dito, espalhados."""
    said = [hours for name, hours in _PERIODS.items() if re.search(rf"\b{name}\b", plain(text))]
    first, last = said[0] if len(said) == 1 else (8, 18)
    length = event.ends_at - event.starts_at
    free = []
    for hour in range(first, last):
        start = timezone.make_aware(datetime.combine(day, time(hour)))
        if start > timezone.now() and start != event.starts_at:
            if is_free(event, start, start + length):
                free.append(start)
    step = max(1, -(-len(free) // SLOTS))
    return free[::step]


def moves(
    events: Iterable[Event], days: list[date], wanted: time | None, text: str
) -> list[tuple[Event, datetime]]:
    """Tudo o que o pedido pode querer dizer. Um só item é um pedido claro."""
    meanings = spoken_times(text).get(wanted, set()) if wanted else set()
    found = []
    for event in events:
        for day in days:
            starts = [timezone.make_aware(datetime.combine(day, hour)) for hour in sorted(meanings)]
            for start in starts or _slots(event, day, text):
                if start > timezone.now() and start != event.starts_at:
                    found.append((event, start))
    # Primeiro o horário comercial: às 3 costuma ser 15h.
    found.sort(key=lambda move: not 7 <= timezone.localtime(move[1]).hour <= 21)
    return found[:MAX_OPTIONS]
