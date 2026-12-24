"""Leitura periódica. As chamadas acontecem fora de transação, e cada gravação confere antes se a
conexão e o calendário ainda são os mesmos."""

import json
import logging
from datetime import datetime, time, timedelta
from time import monotonic

from django.core.cache import cache
from django.db.models import F, Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from apps.agenda.models import Calendar, Event, calendars
from apps.audit.services import record
from apps.core.crypto import decrypt
from apps.core.db import data_scope
from apps.gcalendar import outbox
from apps.gcalendar.client import Client, Failure
from apps.gcalendar.models import Connection, State, Status, Submission
from apps.gcalendar.services import PROVIDER, WRITERS, Gone, drop_submissions, lock, prune
from apps.policy import gate

logger = logging.getLogger(__name__)

EVERY = timedelta(minutes=5)
FULL_EVERY = timedelta(hours=1)  # a janela anda com o relógio, e a leitura completa corrige desvios
AHEAD = timedelta(days=62)
BUDGET = 90  # segundos por rodada; o que faltar fica para a próxima
LOCK = 300
PER_PAGE = 250
MAX_PAGES = 8
MOMENT = timedelta(minutes=1)
# A descrição, os convidados e os anexos nem são pedidos. De `attendees` vem só a resposta do dono.
FIELDS = (
    "summary,accessRole,nextPageToken,nextSyncToken,"
    "items(id,status,summary,location,start,end,transparency,eventType,iCalUID,htmlLink,"
    "attendees(self,responseStatus))"
)
SKIPPED = {"birthday", "workingLocation"}


def _text(value, size: int) -> str:
    return " ".join(str(value or "").replace("\0", "").split())[:size]


def _midnight(day) -> datetime:
    return timezone.make_aware(datetime.combine(day, time.min))


def window() -> tuple[datetime, datetime]:
    start = _midnight(timezone.localdate() - timedelta(days=1))
    return start, start + AHEAD


def _moment(value: dict) -> tuple[datetime, bool]:
    """O segundo valor diz se é um dia inteiro. O dia vale no fuso do Dephus, sem deslocamento."""
    if "date" in value:
        return _midnight(parse_date(value["date"])), True
    found = parse_datetime(value["dateTime"])
    if timezone.is_naive(found):
        raise ValueError("Horário sem fuso.")
    return found, False


def _fields(row: dict) -> dict | None:
    """O que é guardado de um compromisso, ou None se ele não deve aparecer na agenda."""
    if row.get("status") == "cancelled" or row.get("eventType") in SKIPPED:
        return None
    replies = [a.get("responseStatus") for a in row.get("attendees") or [] if a.get("self")]
    reply = replies[0] if replies else "accepted"
    if reply == "declined":
        return None
    (start, all_day), (end, _) = _moment(row["start"]), _moment(row["end"])
    return {
        "title": _text(row.get("summary"), 200) or "Ocupado",  # sem acesso aos detalhes
        "starts_at": start,
        "ends_at": max(end, start + MOMENT),
        "location": _text(row.get("location"), 300),
        "confirmed": row.get("status") != "tentative" and reply == "accepted",
        "all_day": all_day,
        "busy": row.get("transparency") != "transparent" and end > start,
        "uid": _text(row.get("iCalUID"), 1100),
        "url": outbox.link(row.get("htmlLink")),
    }


class _Reading:
    """Tudo o que uma rodada leu de um calendário, conferido e ainda sem gravar."""

    def __init__(self, api: Client, calendar: Calendar):
        self.api, self.calendar, self.started = api, calendar, timezone.now()
        self.start, self.end = window()
        fresh = calendar.full_at and calendar.full_at > max(self.started - FULL_EVERY, self.start)
        self.token = calendar.sync_token if fresh else ""
        try:
            pages = self._pages()
        except Failure as exc:
            if exc.kind != "vencido" or not self.token:
                raise
            self.token = ""
            pages = self._pages()
        try:
            self.name = _text(pages[0].get("summary"), 200)
            self.role = _text(pages[0].get("accessRole"), 40)
            # Uma linha repetida entre as páginas vale pela última.
            rows = {row["id"]: _fields(row) for page in pages for row in page.get("items") or []}
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise Failure("incerto", "O Google devolveu uma resposta inesperada.") from exc
        self.rows = {
            key: row
            for key, row in rows.items()
            if row and row["starts_at"] < self.end and row["ends_at"] > self.start
        }
        self.dropped = [key for key in rows if key not in self.rows]
        self.next = str(pages[-1].get("nextSyncToken") or "")
        self.cut = bool(pages[-1].get("nextPageToken"))

    def _pages(self) -> list[dict]:
        options = {
            "singleEvents": "true",  # cada repetição de uma série vem como um compromisso
            "maxResults": PER_PAGE,
            "maxAttendees": 1,
            "fields": FIELDS,
        }
        if self.token:
            options["syncToken"] = self.token
        else:
            options |= {"timeMin": self.start.isoformat(), "timeMax": self.end.isoformat()}
        pages = []
        while len(pages) < MAX_PAGES:
            pages.append(self.api.events(self.calendar.external_id, **options))
            if not (following := pages[-1].get("nextPageToken")):
                break
            options["pageToken"] = following
        return pages

    def save(self, calendar: Calendar) -> None:
        self._store(calendar)
        gaps = []
        if self.cut:
            gaps.append(f"Há compromissos demais: só {len(self.rows)} foram lidos.")
        if self.role == "freeBusyReader":
            gaps.append("O Google mostra só se o horário está livre ou ocupado.")
        calendar.name, calendar.role, calendar.gaps = self.name, self.role, gaps
        if calendar.can_write and self.role not in WRITERS:
            calendar.can_write = False
            waiting = Submission.objects.filter(calendar=calendar, status=Status.QUEUED)
            drop_submissions(waiting, "O Google deixou de permitir a escrita neste calendário.")
        # Leitura cortada não pode virar base de uma incremental.
        calendar.sync_token = "" if self.cut else self.next
        if not self.token:
            calendar.full_at = self.started
        calendar.synced_at, calendar.next_at = self.started, self.started + EVERY
        calendar.failures, calendar.error = 0, ""
        calendar.save()

    def _store(self, calendar: Calendar) -> None:
        """Grava só o que mudou. O compromisso que continua mantém o número, usado por avisos."""
        stored = {event.external_id: event for event in calendar.events.all()}
        gone = self.dropped if self.token else stored.keys() - self.rows.keys()
        calendar.events.filter(external_id__in=gone).delete()
        scope = {"owner_id": calendar.owner_id, "context_id": calendar.context_id}
        fresh = []
        for key, values in self.rows.items():
            event = stored.get(key)
            if event is None:
                fresh.append(Event(**scope, calendar=calendar, external_id=key, **values))
            elif changed := [f for f, value in values.items() if getattr(event, f) != value]:
                for field in changed:
                    setattr(event, field, values[field])
                event.save(update_fields=[*changed, "updated_at"])
        Event.objects.bulk_create(fresh)


def _sync(owner_id, mark, api: Client, calendar: Calendar) -> None:
    try:
        reading, failure = _Reading(api, calendar), None
    except Failure as exc:
        reading, failure = None, exc
    with data_scope(owner_id):
        lock(owner_id, mark)
        current = Calendar.objects.select_for_update(of=["self"]).filter(pk=calendar.pk).first()
        if current is None:
            return
        if reading:
            reading.save(current)
            return
        if failure.kind == "negado":  # perdeu o acesso: a cópia não pode continuar aqui
            current.events.all().delete()
            current.sync_token, current.role = "", ""
        if failure.kind not in ("chave", "ritmo"):
            current.failures = min(current.failures + 1, 10)
            current.error = str(failure)
            wait = min(3600, 60 * 2**current.failures)
            current.next_at = timezone.now() + timedelta(seconds=wait)
        current.save()
    if failure.kind in ("chave", "ritmo", "fora"):
        raise failure


def _next(owner_id, mark) -> Calendar | None:
    with data_scope(owner_id):
        lock(owner_id, mark)
        if gate.is_stopped(owner_id):
            return None
        due = calendars().filter(
            Q(next_at=None) | Q(next_at__lte=timezone.now()), owner_id=owner_id, provider=PROVIDER
        )
        return due.order_by(F("next_at").asc(nulls_first=True), "created_at").first()


def _cycle(owner_id, mark, api: Client, connection: Connection) -> None:
    started = monotonic()
    if connection.state == State.CHECKING:
        api.login()
        with data_scope(owner_id):
            connection = lock(owner_id, mark)
            connection.state, connection.connected_at = State.CONNECTED, timezone.now()
            connection.save()
            record("google_agenda.conectado", user_id=owner_id)
    outbox.run(owner_id, mark, api)
    seen = set()
    while monotonic() - started < BUDGET:
        calendar = _next(owner_id, mark)
        if calendar is None or calendar.pk in seen:
            break
        seen.add(calendar.pk)
        _sync(owner_id, mark, api, calendar)
    if connection.failures or connection.error:
        with data_scope(owner_id):
            connection = lock(owner_id, mark)
            connection.failures, connection.error, connection.retry_at = 0, "", None
            connection.save()


def _keep_failure(owner_id, mark, failure: Failure) -> None:
    with data_scope(owner_id):
        connection = lock(owner_id, mark)
        connection.error = str(failure)
        if failure.kind == "chave":
            connection.state = State.BLOCKED
            record("google_agenda.chave_recusada", user_id=owner_id)
        else:
            if failure.kind != "ritmo":  # a pausa pedida não é defeito
                connection.failures = min(connection.failures + 1, 10)
            wait = failure.wait or min(900, 30 * 2**connection.failures)
            connection.retry_at = timezone.now() + timedelta(seconds=wait)
        connection.save()


def _start(owner_id) -> Connection | None:
    with data_scope(owner_id):
        prune(owner_id)
        connection = Connection.objects.filter(owner_id=owner_id).first()
        if connection is None or not connection.key:
            return None
        if gate.is_stopped(owner_id):
            waiting = Submission.objects.filter(owner_id=owner_id, status=Status.QUEUED)
            drop_submissions(waiting, "Cancelado pela parada geral.")
            return None
        if connection.state not in (State.CHECKING, State.CONNECTED):
            return None
        if connection.retry_at and connection.retry_at > timezone.now():
            return None
        return connection


def run(owner_id) -> None:
    """Uma rodada. Duas ao mesmo tempo só gastariam consultas, então a segunda desiste."""
    key = f"google-agenda:rodada:{owner_id}"
    if not cache.add(key, "1", LOCK):
        return
    try:
        connection = _start(owner_id)
        if connection is None:
            return
        mark = connection.key
        try:
            _cycle(owner_id, mark, Client(json.loads(decrypt(mark))), connection)
        except Failure as exc:
            _keep_failure(owner_id, mark, exc)
    except Gone:
        logger.info("A conexão com o Google Agenda mudou durante a rodada.")
    finally:
        cache.delete(key)
