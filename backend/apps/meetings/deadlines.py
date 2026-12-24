"""Transforma um prazo falado em data, a partir do dia da reunião. Na dúvida, devolve nada: o
prazo continua escrito como foi dito e o dono decide."""

import calendar
import re
from datetime import date, timedelta

from apps.core.text import plain

_MONTHS = (
    "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro"
).split()
_DAYS = "segunda terca quarta quinta sexta sabado domingo".split()
_VAGUE = re.compile(r"\b(que vem|proxim[ao]s?|outr[ao]|seguinte|ou|antes|depois da|depois do)\b")


def _date(day: int, month: int, meeting: date, year: int | None = None) -> date | None:
    try:
        found = date(year or meeting.year, month, day)
        if not year and found < meeting:  # em dezembro, "10 de janeiro" é do ano seguinte
            found = date(meeting.year + 1, month, day)
    except ValueError:
        return None
    return found


def resolve(words: str, meeting: date) -> date | None:
    text = plain(words)
    if found := re.findall(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", text):
        day, month, year = found[0]
        return None if len(found) > 1 else _date(int(day), int(month), meeting, int(year or 0))
    months = "|".join(_MONTHS)
    if found := re.findall(rf"\b(\d{{1,2}})o? de ({months})(?: de (\d{{4}}))?\b", text):
        day, month, year = found[0]
        month = _MONTHS.index(month) + 1
        return None if len(found) > 1 else _date(int(day), month, meeting, int(year or 0))
    if _VAGUE.search(text):
        return None
    options = set()
    if "depois de amanha" in text:
        options.add(meeting + timedelta(days=2))
    elif re.search(r"\bamanha\b", text):
        options.add(meeting + timedelta(days=1))
    if re.search(r"\bhoje\b", text):
        options.add(meeting)
    if re.search(r"\b(fim|final) do mes\b", text):
        options.add(meeting.replace(day=calendar.monthrange(meeting.year, meeting.month)[1]))
    for number, name in enumerate(_DAYS):
        if re.search(rf"\b{name}\b", text):
            options.add(meeting + timedelta(days=(number - meeting.weekday() - 1) % 7 + 1))
    return options.pop() if len(options) == 1 else None
