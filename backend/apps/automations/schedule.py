"""Contas de horário, sempre no fuso do dono."""

from calendar import monthrange
from datetime import datetime, timedelta

from django.utils import timezone

from apps.automations.definition import Schedule


def _matches(trigger: Schedule, day) -> bool:
    if trigger.month_day:
        return day.day == min(trigger.month_day, monthrange(day.year, day.month)[1])
    return day.weekday() in trigger.weekdays


def _search(trigger: Schedule, moment: datetime, step: int) -> datetime:
    """O horário mais próximo de `moment`: depois dele (step 1) ou até ele (step -1)."""
    day = timezone.localtime(moment).date()
    for _ in range(63):  # um dia do mês sempre aparece neste intervalo
        if _matches(trigger, day):
            found = timezone.make_aware(datetime.combine(day, trigger.clock))
            if found > moment if step > 0 else found <= moment:
                return found
        day += timedelta(days=step)
    raise ValueError("Gatilho sem próxima data")


def next_after(trigger: Schedule, moment: datetime) -> datetime:
    return _search(trigger, moment, 1)


def last_until(trigger: Schedule, moment: datetime) -> datetime:
    return _search(trigger, moment, -1)


def upcoming(trigger: Schedule, moment: datetime, count: int = 5) -> list[datetime]:
    found = []
    for _ in range(count):
        moment = next_after(trigger, moment)
        found.append(moment)
    return found
