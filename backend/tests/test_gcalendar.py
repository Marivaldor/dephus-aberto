import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    load_pem_private_key,
)
from django.core.cache import cache
from django.db import connection as database
from django.utils import timezone

from apps.agenda.models import Calendar, Event, between
from apps.audit.models import AuditEvent
from apps.automations import reports
from apps.briefing import services as briefing
from apps.briefing.models import BriefingItem, Section
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import activate_scope, data_scope
from apps.gcalendar import client, outbox, services, simulated, sync, tasks
from apps.gcalendar.models import Connection, State, Status, Submission
from apps.heartbeat import engine
from apps.heartbeat.models import Signal
from apps.notifications.models import Notification, NotificationSettings
from apps.operations.readers import READERS
from apps.planning.services import _busy
from apps.policy import gate
from apps.policy.models import ActionRequest, ToolAuthorization
from apps.policy.models import Status as ActionStatus
from apps.policy.tasks import execute_action
from tests.test_github import approved, enable_chat, queue, talk  # noqa: F401

URL = "/api/v1/google-calendar"
KEY = simulated.key_file()
MAIN, TEAM = simulated.MAIN, simulated.TEAM
at = simulated.at


@pytest.fixture(autouse=True)
def fast(monkeypatch, settings, owner):
    settings.AI_SIMULATED = True
    monkeypatch.setattr(tasks.run, "delay", lambda *args: None)
    activate_scope(owner.pk)
    NotificationSettings.objects.create(
        owner=owner, quiet_start="00:00", quiet_end="00:00", daily_limit=100
    )


def cycle(owner):
    sync.run(owner.pk)
    activate_scope(owner.pk)


def again(owner):
    """Antecipa tudo o que estava marcado para depois."""
    Calendar.objects.update(next_at=None)
    Connection.objects.update(retry_at=None)
    Submission.objects.update(retry_at=None)
    cycle(owner)


def connection():
    return Connection.objects.get()


def connect(browser, owner, key=KEY):
    browser.confirm_code()
    answer = browser.send("put", URL, {"key": key})
    assert answer.status_code == 200, answer.content
    cycle(owner)


def choose(browser, owner, external_id=MAIN, context="pessoal", write=False):
    body = {"external_id": external_id, "context": context}
    answer = browser.send("post", f"{URL}/calendars", body)
    assert answer.status_code == 200, answer.content
    cycle(owner)
    found = Calendar.objects.get(external_id=external_id)
    if write:
        path = f"{URL}/calendars/{found.pk}"
        assert browser.send("patch", path, {"can_write": True}).status_code == 200
        activate_scope(owner.pk)
        found.refresh_from_db()
    return found


@pytest.fixture
def calendar(signed_in, owner):
    connect(signed_in, owner)
    return choose(signed_in, owner, write=True)


def titles():
    return [e.title for e in Event.objects.exclude(calendar=None)]


def submit(calendar, title="Revisão", start=None, hours=1):
    start = start or at(5, 10)
    arguments = {
        "calendario": calendar.external_id,
        "titulo": title,
        "inicio": start.isoformat(),
        "fim": (start + timedelta(hours=hours)).isoformat(),
        "local": "Sala 2",
    }
    answer = services.queue_event(calendar.context, arguments)
    assert answer.startswith("Na fila"), answer
    return Submission.objects.latest("created_at")


def posted() -> list:
    """O que existe de fato do outro lado."""
    events = simulated.load()["calendars"][MAIN]["events"].values()
    return [e for e in events if e["id"].startswith("dephus")]


# Conexão


def _changed(**fields):
    return json.dumps({**json.loads(KEY), **fields})


def _elliptic():
    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode()


@pytest.mark.parametrize(
    "wrong",
    [
        "",
        "[]",
        "{",
        _changed(type="authorized_user"),
        _changed(client_email="alguem@gmail.com"),
        _changed(client_email=None),
        _changed(private_key="abc"),
        _changed(private_key=_elliptic()),
        _changed(extra="a" * 20_000),
    ],
)
def test_wrong_key_files_are_refused(signed_in, wrong):
    signed_in.confirm_code()
    assert signed_in.send("put", URL, {"key": wrong}).status_code == 400
    assert not Connection.objects.exists()


def test_changes_need_a_recent_second_factor(signed_in, settings):
    settings.ACCOUNT_REAUTHENTICATION_TIMEOUT = 0
    assert signed_in.send("put", URL, {"key": KEY}).status_code == 403
    assert signed_in.send("post", f"{URL}/calendars", {}).status_code == 403


def test_connection_is_checked_and_the_key_never_shows(signed_in, owner):
    connect(signed_in, owner)
    answer = signed_in.get(URL)
    assert answer.json()["state"] == "conectado"
    assert answer.json()["email"] == simulated.EMAIL
    secret = json.loads(KEY)["private_key"]
    assert "PRIVATE KEY" not in answer.content.decode()
    assert "PRIVATE KEY" not in connection().key and secret[40:90] not in connection().key
    assert not any("PRIVATE" in str(e.details) for e in AuditEvent.objects.all())


def test_refused_key_suspends_until_the_owner_acts(signed_in, owner, monkeypatch):
    connect(signed_in, owner, simulated.key_file("recusada@x.iam.gserviceaccount.com"))
    assert connection().state == State.BLOCKED and "relógio" in connection().error
    monkeypatch.setattr(client, "exchange", lambda *args: pytest.fail("não devia chamar"))
    again(owner)
    assert signed_in.send("post", f"{URL}/retry").json()["state"] == "conferindo"


def test_disabled_api_is_explained_and_keeps_calendars_and_queue(owner, calendar):
    item = submit(calendar)
    simulated.fail("desligada", "POST")
    again(owner)
    assert connection().state == State.BLOCKED and "Ative" in connection().error
    item.refresh_from_db()
    assert item.status == Status.QUEUED and titles()
    services.retry(connection())
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and len(posted()) == 1


# Calendários e contextos


def test_calendar_belongs_to_a_single_context(signed_in, owner, calendar):
    body = {"external_id": MAIN.upper(), "context": "empresa"}
    assert signed_in.send("post", f"{URL}/calendars", body).status_code == 400
    for wrong in ("primary", "", "https://x.example/a", "a b@c.com"):
        body = {"external_id": wrong, "context": "empresa"}
        assert signed_in.send("post", f"{URL}/calendars", body).status_code == 400


def test_context_without_formal_authorization_is_closed(signed_in, owner):
    connect(signed_in, owner)
    body = {"external_id": MAIN, "context": "profissional"}
    assert signed_in.send("post", f"{URL}/calendars", body).status_code == 400


def test_lost_authorization_stops_reading_showing_and_writing(signed_in, owner, calendar):
    item = submit(calendar)
    Context.objects.filter(pk=calendar.context_id).update(requires_authorization=True)
    before = Calendar.objects.get().synced_at
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.CANCELLED and not posted()
    assert Calendar.objects.get().synced_at == before
    assert not between(at(0, 0), at(30, 0)).exists()
    assert signed_in.get("/api/v1/events").json() == []
    shown = signed_in.get(URL).json()["calendars"][0]
    assert shown["blocked"] and shown["events"] == 0


def test_other_user_sees_nothing(owner, other_user, calendar):
    submit(calendar)
    activate_scope(other_user.pk)
    for model in (Connection, Calendar, Event, Submission):
        assert not model.objects.exists()


# Leitura


def test_first_reading(signed_in, owner, calendar):
    assert calendar.name == "Agenda do dono" and calendar.synced_at and calendar.sync_token
    dentist, holiday = Event.objects.order_by("starts_at")
    assert (dentist.title, dentist.starts_at, dentist.location) == ("Dentista", at(1, 9), "Centro")
    assert dentist.busy and not dentist.all_day and dentist.context.slug == "pessoal"
    assert (holiday.starts_at, holiday.ends_at) == (at(2, 0), at(3, 0))
    assert holiday.all_day and not holiday.busy
    shown = signed_in.get("/api/v1/events").json()[0]
    assert shown["calendar"] == "Agenda do dono" and shown["url"].startswith("https://www.google")


def test_series_come_as_separate_events(signed_in, owner):
    connect(signed_in, owner)
    choose(signed_in, owner, TEAM, "desenvolvimento")
    assert titles() == ["Alinhamento"] * 3


def test_next_readings_bring_only_changes(owner, calendar, monkeypatch):
    calls, real = [], client.exchange
    monkeypatch.setattr(client, "exchange", lambda m, u, *a: calls.append(u) or real(m, u, *a))
    kept = Event.objects.get(title="Dentista")
    simulated.change("evento1", summary="Dentista remarcado")
    simulated.cancel("evento2")
    simulated.add("Novo", at(4, 8), at(4, 9))
    simulated.add("Longe demais", at(200, 8), at(200, 9))
    again(owner)
    assert titles() == ["Dentista remarcado", "Novo"]
    kept.refresh_from_db()  # o mesmo registro, para não repetir lembretes
    assert kept.title == "Dentista remarcado"
    [query] = [parse_qs(urlsplit(u).query) for u in calls if "/calendars/" in u]
    assert "syncToken" in query and "timeMin" not in query
    assert "description" not in query["fields"][0] and "email" not in query["fields"][0]


def test_expired_marker_reads_everything_again(owner, calendar):
    simulated.cancel("evento1")
    simulated.expire()
    again(owner)
    assert titles() == ["Feriado"] and not Calendar.objects.get().error


def test_full_reading_every_hour_drops_what_vanished(owner, calendar):
    Event.objects.create(
        owner=owner,
        context=calendar.context,
        calendar=calendar,
        external_id="fantasma",
        title="Fantasma",
        starts_at=at(1, 9),
        ends_at=at(1, 10),
    )
    again(owner)
    assert "Fantasma" in titles()
    Calendar.objects.update(full_at=timezone.now() - timedelta(hours=2))
    again(owner)
    assert "Fantasma" not in titles()


def test_pages_and_the_limit(owner, calendar, monkeypatch):
    monkeypatch.setattr(sync, "PER_PAGE", 1)
    simulated.add("Terceiro", at(4, 8), at(4, 9))
    Calendar.objects.update(sync_token="", full_at=None)
    again(owner)
    assert len(titles()) == 3 and not Calendar.objects.get().gaps
    monkeypatch.setattr(sync, "MAX_PAGES", 2)
    Calendar.objects.update(sync_token="", full_at=None)
    again(owner)
    found = Calendar.objects.get()
    assert len(titles()) == 2 and "demais" in found.gaps[0] and not found.sync_token


def test_what_does_not_enter_the_agenda(owner, calendar):
    def invited(reply):
        return [{"self": True, "responseStatus": reply}]

    simulated.add("Recusado", at(4, 8), at(4, 9), attendees=invited("declined"))
    simulated.add("Aniversário", at(4, 0), at(5, 0), all_day=True, eventType="birthday")
    simulated.add("Casa", at(4, 0), at(5, 0), all_day=True, eventType="workingLocation")
    simulated.add("Talvez", at(4, 10), at(4, 11), attendees=invited("needsAction"))
    simulated.add("Instante", at(4, 12), at(4, 12))
    simulated.add("", at(4, 13), at(4, 14), summary=None, htmlLink="javascript:alert(1)")
    again(owner)
    assert titles() == ["Dentista", "Feriado", "Talvez", "Instante", "Ocupado"]
    assert not Event.objects.get(title="Talvez").confirmed
    assert not Event.objects.get(title="Instante").busy
    assert Event.objects.get(title="Ocupado").url == ""


def test_other_time_zone_keeps_the_instant(owner, calendar):
    moment = {"dateTime": f"{timezone.localdate() + timedelta(days=4)}T12:00:00Z"}
    late = {"dateTime": f"{timezone.localdate() + timedelta(days=4)}T15:00:00+02:00"}
    simulated.change("evento1", summary="Fora", start=moment, end=late)
    again(owner)
    found = Event.objects.get(title="Fora")
    assert (found.starts_at, found.ends_at) == (at(4, 9), at(4, 10))


@pytest.mark.parametrize(
    "broken",
    [{"start": {}}, {"start": {"dateTime": "ontem"}}, {"end": None}, {"attendees": 3}],
)
def test_strange_answers_do_not_break_the_cycle(owner, calendar, broken):
    simulated.change("evento1", **broken)
    again(owner)
    found = Calendar.objects.get()
    assert found.error and found.failures == 1 and "Dentista" in titles()


def test_lost_sharing_erases_the_copy(owner, calendar):
    simulated.share(MAIN, "")
    again(owner)
    found = Calendar.objects.get()
    assert not titles() and "compartilhamento" in found.error and found.next_at
    assert connection().state == State.CONNECTED


def test_reduced_access_switches_writing_off(signed_in, owner, calendar):
    item = submit(calendar)
    Submission.objects.update(retry_at=timezone.now() + timedelta(hours=1))
    simulated.share(MAIN, "reader")
    Calendar.objects.update(next_at=None)
    cycle(owner)
    item.refresh_from_db()
    assert not Calendar.objects.get().can_write and item.status == Status.CANCELLED
    path = f"{URL}/calendars/{calendar.pk}"
    assert signed_in.send("patch", path, {"can_write": True}).status_code == 400


@pytest.mark.parametrize(("fault", "failures"), [("fora", 1), ("ritmo", 0)])
@pytest.mark.parametrize("place", ["GET", "TOKEN"])
def test_failures_wait_and_recover(owner, calendar, fault, failures, place):
    simulated.fail(fault, place)
    again(owner)
    assert connection().failures == failures and connection().retry_at > timezone.now()
    again(owner)
    assert (connection().failures, connection().error) == (0, "")


def test_general_stop_reads_and_sends_nothing(owner, calendar, monkeypatch):
    item = submit(calendar)
    gate.stop(owner.pk)
    monkeypatch.setattr(client, "exchange", lambda *args: pytest.fail("não devia chamar"))
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.CANCELLED


def test_two_cycles_at_once(owner, calendar, monkeypatch):
    cache.add(f"google-agenda:rodada:{owner.pk}", "1", 60)
    monkeypatch.setattr(client, "exchange", lambda *args: pytest.fail("não devia chamar"))
    again(owner)


def test_http_never_runs_inside_a_transaction(owner, calendar, monkeypatch):
    """O teste já vive em uma transação: conta os níveis abertos a mais durante a chamada."""
    levels, real, base = set(), client.exchange, len(database.savepoint_ids)

    def spy(*args):
        levels.add(len(database.savepoint_ids) - base)
        return real(*args)

    monkeypatch.setattr(client, "exchange", spy)
    submit(calendar)
    again(owner)
    assert levels == {0}


# Escrita


def test_read_only_calendar_refuses_to_write(signed_in, owner):
    connect(signed_in, owner)
    found = choose(signed_in, owner, TEAM)
    path = f"{URL}/calendars/{found.pk}"
    assert signed_in.send("patch", path, {"can_write": True}).status_code == 400
    arguments = {"calendario": TEAM, "titulo": "x", "inicio": "", "fim": "", "local": ""}
    assert services.queue_event(found.context, arguments).startswith("Nada foi enviado.")


def test_event_is_created_once_and_appears_in_the_agenda(owner, calendar):
    item = submit(calendar)
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and item.url
    [found] = posted()
    assert (found["summary"], found["location"]) == ("Revisão", "Sala 2")
    assert Event.objects.get(title="Revisão").starts_at == at(5, 10)
    again(owner)
    assert len(posted()) == 1


def test_lost_confirmation_is_found_and_not_repeated(owner, calendar):
    item = submit(calendar)
    simulated.fail("incerto", "POST")
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.VERIFYING and item.retry_at > timezone.now()
    again(owner)
    item.refresh_from_db()
    assert (item.status, item.attempts) == (Status.SENT, 1) and len(posted()) == 1


def test_unsent_event_is_repeated_with_the_same_code(owner, calendar):
    item = submit(calendar)
    simulated.fail("perdido", "POST")
    cycle(owner)
    again(owner)
    item.refresh_from_db()
    assert (item.status, item.attempts) == (Status.SENT, 2)
    assert [e["id"] for e in posted()] == [item.event_id]


def test_process_killed_while_sending(owner, calendar):
    item = submit(calendar)
    cycle(owner)
    old = timezone.now() - timedelta(minutes=5)
    Submission.objects.update(status=Status.SENDING, finished_at=None, changed_at=old)
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and simulated.load()["writes"] == 1


def test_repeated_code_counts_as_sent(owner, calendar):
    item = submit(calendar)
    simulated.add("Revisão", at(5, 10), at(5, 11), key=item.event_id)
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and simulated.load()["writes"] == 0


def test_event_deleted_in_google_is_not_created_again(owner, calendar):
    item = submit(calendar)
    simulated.fail("incerto", "POST")
    cycle(owner)
    simulated.cancel(item.event_id)
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and "apagado" in item.error
    assert simulated.load()["writes"] == 1


@pytest.mark.parametrize("fault", ["fora", "ritmo", "chave"])
def test_not_sent_goes_back_to_the_queue(owner, calendar, fault):
    item = submit(calendar)
    simulated.fail(fault, "POST")
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.QUEUED and not posted()
    if fault == "chave":
        services.retry(connection())
    again(owner)
    assert len(posted()) == 1


def test_attempts_end_and_the_owner_is_told(owner, calendar):
    item = submit(calendar)
    for _ in range(2 * outbox.MAX_ATTEMPTS):
        simulated.fail("perdido", "POST")
        again(owner)
    item.refresh_from_db()
    assert item.status == Status.UNCERTAIN and item.attempts == outbox.MAX_ATTEMPTS
    assert Notification.objects.filter(source="google-agenda-envios").count() == 1


def test_refused_write_and_past_time_warn_the_owner(owner, calendar):
    submit(calendar)
    simulated.share(MAIN, "reader")
    cycle(owner)
    assert Submission.objects.get().status == Status.FAILED
    simulated.share(MAIN, "writer")
    Calendar.objects.update(can_write=True)
    old = submit(calendar, start=at(-1, 8))
    cycle(owner)
    old.refresh_from_db()
    assert old.status == Status.CANCELLED and "passou" in old.error
    assert Notification.objects.filter(source="google-agenda-envios").count() == 2


def test_cancel_from_the_operation_center(signed_in, owner, calendar):
    item = submit(calendar)
    work = READERS["google-agenda"].read(READERS["google-agenda"].rows().get())
    assert work.can == ["cancelar"] and work.title == "Compromisso em Agenda do dono: Revisão"
    path = f"/api/v1/operations/google-agenda/{item.pk}/cancelar"
    assert signed_in.send("post", path).status_code == 202
    cycle(owner)
    assert not posted()


# Desconexão


def test_disconnect_erases_key_copy_queue_and_derived_texts(signed_in, owner, calendar):
    simulated.add("Choque A", at(0, 0), at(1, 0))
    simulated.add("Choque B", at(0, 0), at(1, 0))
    again(owner)
    Event.objects.create(
        owner=owner,
        context=calendar.context,
        title="Meu",
        starts_at=at(1, 9),
        ends_at=at(1, 10),
    )
    engine.collect(owner.pk)
    with data_scope(owner.pk):
        briefing.generate(owner.pk)
    activate_scope(owner.pk)
    assert Signal.objects.filter(collector="agenda-conflitos").exists()
    assert "Choque" in str([i.title for i in BriefingItem.objects.all()])
    item = submit(calendar)
    assert signed_in.send("delete", URL).json()["state"] == "revogado"
    activate_scope(owner.pk)
    assert connection().key == "" and connection().email == ""
    assert not Calendar.objects.exists()
    assert [e.title for e in Event.objects.all()] == ["Meu"]  # o que o dono escreveu fica
    assert "Choque" not in str([i.title for i in BriefingItem.objects.all()])
    assert not Signal.objects.filter(collector__startswith="agenda-").exists()
    assert "Choque" not in str([n.body for n in Notification.objects.all()])
    item.refresh_from_db()
    assert (item.status, item.calendar) == (Status.CANCELLED, None)
    cycle(owner)
    assert not posted()


def test_disconnect_while_google_answers(owner, calendar, monkeypatch):
    real = client.exchange

    def slow(method, url, *args):
        answer = real(method, url, *args)
        if "/calendars/" in url and connection().key:
            services.disconnect(connection(), None)
        return answer

    monkeypatch.setattr(client, "exchange", slow)
    again(owner)
    assert connection().state == State.REVOKED and not Event.objects.exists()


def test_removing_a_calendar_keeps_the_others(signed_in, owner, calendar):
    team = choose(signed_in, owner, TEAM, "desenvolvimento")
    assert signed_in.send("delete", f"{URL}/calendars/{calendar.pk}").status_code == 200
    activate_scope(owner.pk)
    assert [c.pk for c in Calendar.objects.all()] == [team.pk]
    assert titles() == ["Alinhamento"] * 3


# Uso nos outros módulos


def test_copied_event_is_not_edited_here(signed_in, owner, calendar):
    path = f"/api/v1/events/{Event.objects.first().pk}"
    assert signed_in.send("patch", path, {"title": "Outro"}).status_code == 400
    assert signed_in.send("delete", path).status_code == 400
    created = signed_in.send(
        "post",
        "/api/v1/contexts/pessoal/events",
        {
            "title": "Meu",
            "starts_at": at(1, 8).isoformat(),
            "ends_at": at(1, 9).isoformat(),
            "calendar": str(calendar.pk),
            "all_day": True,
        },
    ).json()
    assert created["calendar"] == "" and created["all_day"] is False


def test_chat_proposal_always_waits(signed_in, owner, calendar, queue, approved):  # noqa: F811
    enable_chat(owner, "pessoal", AutonomyLevel.EXECUTOR)
    ToolAuthorization.objects.create(owner=owner, context=calendar.context, tool=services.CREATE)
    order = {"titulo": "Consulta", "inicio": f"{at(1, 9):%Y-%m-%dT%H:%M}"}
    text = f"use propor_compromisso_google {json.dumps(order)}"
    talk(signed_in, owner, queue, text, "pessoal")
    request = ActionRequest.objects.get()
    assert request.status == ActionStatus.PENDING and not approved
    assert request.preview[0] == "Google Agenda: Agenda do dono, sem convidados"
    assert request.preview[-1] == "No mesmo horário: Dentista"
    cycle(owner)
    assert not posted()
    gate.approve(request, request.fingerprint)
    execute_action(*approved.pop())
    cycle(owner)
    assert [e["summary"] for e in posted()] == ["Consulta"]


def test_chat_reads_only_its_context(signed_in, owner, calendar, queue):  # noqa: F811
    enable_chat(owner, "pessoal")
    enable_chat(owner)
    order = {"inicio": str(at(0, 0).date()), "fim": str(at(9, 0).date())}
    text = f"use consultar_agenda {json.dumps(order)}"
    reply = talk(signed_in, owner, queue, text, "pessoal")
    assert "Dentista" in reply["content"] and "dia inteiro: Feriado" in reply["content"]
    assert "Dentista" not in talk(signed_in, owner, queue, text)["content"]
    refused = 'use propor_compromisso_google {"titulo":"x","inicio":"2030-01-01T10:00"}'
    reply = talk(signed_in, owner, queue, refused)
    assert not ActionRequest.objects.exists()


def test_briefing_uses_the_copy_and_declares_old_data(owner, calendar):
    simulated.add("Dia cheio", at(0, 0), at(1, 0), all_day=True, transparency="transparent")
    simulated.add("Convite", at(0, 14), at(0, 15), iCalUID="mesmo")
    simulated.add("Convite", at(0, 14), at(0, 15), iCalUID="mesmo")
    simulated.add("Outra", at(0, 14), at(0, 16), transparency="transparent")
    again(owner)
    found = briefing.generate(owner.pk)
    meetings = [i.title for i in found.items.filter(section=Section.MEETING)]
    assert meetings[0] == "Dia inteiro: Dia cheio" and "14:00 às 15:00: Convite" in meetings
    assert not found.items.filter(section=Section.CONFLICT).exists()
    Calendar.objects.update(synced_at=timezone.now() - timedelta(hours=2))
    source = next(s for s in briefing.generate(owner.pk).sources if s["key"] == "agenda")
    assert source["state"] == "desatualizada" and "Agenda do dono" not in source["detail"]


def test_conflicts_warn_once_without_crossing_contexts(signed_in, owner, calendar):
    soon = timezone.now() + timedelta(hours=2)
    simulated.add("Médico", soon, soon + timedelta(hours=1))
    simulated.add("Escola", soon, soon + timedelta(hours=1))
    simulated.add("Entrega", soon, soon + timedelta(hours=1), TEAM)
    choose(signed_in, owner, TEAM, "desenvolvimento")
    again(owner)
    for _ in range(2):
        engine.collect(owner.pk)
        activate_scope(owner.pk)
    [notice] = Notification.objects.filter(source="agenda-conflitos")
    assert notice.context.slug == "pessoal" and "Entrega" not in notice.body
    assert "Médico" in notice.body and "Escola" in notice.body


def test_monitoring_tells_about_the_connection(owner, calendar):
    simulated.fail("chave", "TOKEN")
    again(owner)
    engine.collect(owner.pk)
    activate_scope(owner.pk)
    assert Signal.objects.get(collector="agenda-conexao").title == "Google Agenda suspenso"


def test_planning_and_report(owner, calendar):
    plan = type("Plan", (), {"owner_id": owner.pk, "context_id": calendar.context_id})
    busy = _busy(plan, timezone.now())
    assert (at(1, 9), at(1, 10)) in busy and (at(2, 0), at(3, 0)) not in busy
    with data_scope(owner.pk, calendar.context_id):
        section = reports.week_plan()[-1]
    expected = f"{at(1, 9):%d/%m às %H:%M}: Dentista"
    assert expected in section["items"] or at(1, 9).weekday() == 0  # no domingo, já é outra semana


def test_old_submissions_are_pruned(owner, calendar):
    submit(calendar)
    cycle(owner)
    Submission.objects.update(created_at=timezone.now() - timedelta(days=31))
    cycle(owner)
    assert not Submission.objects.exists()


# Protocolo, com um servidor local que fala como a API


class FakeGoogle(BaseHTTPRequestHandler):
    status, headers_out, answer = 200, {}, {}
    login = (200, {"access_token": "acesso", "expires_in": 3600})
    seen: list = []

    def _reply(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.seen.append((self.command, self.path, dict(self.headers), body))
        status, headers, answer = self.status, self.headers_out, self.answer
        if self.path == "/token":
            (status, answer), headers = self.login, {}
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(answer if isinstance(answer, bytes) else json.dumps(answer).encode())

    do_GET = do_POST = _reply

    def log_message(self, *args):
        pass


@pytest.fixture
def server(settings):
    settings.AI_SIMULATED = False
    FakeGoogle.status, FakeGoogle.headers_out, FakeGoogle.answer = 200, {}, {}
    FakeGoogle.login = (200, {"access_token": "acesso", "expires_in": 3600})
    FakeGoogle.seen = []
    found = HTTPServer(("127.0.0.1", 0), FakeGoogle)
    threading.Thread(target=found.serve_forever, daemon=True).start()
    settings.GOOGLE_TOKEN_URL = f"http://127.0.0.1:{found.server_port}/token"
    settings.GOOGLE_CALENDAR_URL = f"http://127.0.0.1:{found.server_port}/calendar/v3"
    yield FakeGoogle
    found.shutdown()
    found.server_close()


def api():
    return client.Client(services.parse_key(KEY))


def test_protocol(server):
    google = api()
    google.events("a+b@x.com", maxResults=1)
    google.events("a+b@x.com", maxResults=1)
    google.insert(MAIN, {"id": "dephus1"})
    login, first, _, second_login, insert = server.seen
    form = parse_qs(login[3].decode())
    assert form["grant_type"] == [client.GRANT]
    public = load_pem_private_key(json.loads(KEY)["private_key"].encode(), None).public_key()
    claims = jwt.decode(
        form["assertion"][0], public, algorithms=["RS256"], audience=client.AUDIENCE
    )
    assert (claims["iss"], claims["scope"]) == (simulated.EMAIL, client.READ)
    assert claims["exp"] - claims["iat"] == 3600
    assert first[1] == "/calendar/v3/calendars/a%2Bb%40x.com/events?maxResults=1"
    assert first[2]["Authorization"] == "Bearer acesso" and first[2]["User-Agent"] == "dephus"
    wide = parse_qs(second_login[3].decode())["assertion"][0]
    assert jwt.decode(wide, options={"verify_signature": False})["scope"] == client.WRITE
    assert insert[0] == "POST" and "sendUpdates=none" in insert[1]
    assert json.loads(insert[3]) == {"id": "dephus1"}


def reason(code, name):
    return {"error": {"code": code, "errors": [{"domain": "usageLimits", "reason": name}]}}


@pytest.mark.parametrize(
    ("status", "headers", "answer", "kind", "wait"),
    [
        (401, {}, reason(401, "authError"), "chave", 0),
        (403, {}, reason(403, "forbidden"), "negado", 0),
        (403, {}, reason(403, "accessNotConfigured"), "chave", 0),
        (403, {}, {"error": {"details": [{"reason": "SERVICE_DISABLED"}]}}, "chave", 0),
        (403, {}, reason(403, "userRateLimitExceeded"), "ritmo", 60),
        (403, {"Retry-After": "17"}, reason(403, "rateLimitExceeded"), "ritmo", 17),
        (429, {"Retry-After": "999999"}, {}, "ritmo", client.MAX_WAIT),
        (404, {}, reason(404, "notFound"), "negado", 0),
        (409, {}, reason(409, "duplicate"), "repetido", 0),
        (410, {}, reason(410, "fullSyncRequired"), "vencido", 0),
        (400, {}, {"error": "texto"}, "recusado", 0),
        (302, {"Location": "http://outro.example"}, {}, "recusado", 0),
        (503, {}, {}, "incerto", 0),
        (200, {}, b"<html>", "incerto", 0),
        (200, {}, [], "incerto", 0),
    ],
)
def test_protocol_errors(server, status, headers, answer, kind, wait):
    server.status, server.headers_out, server.answer = status, headers, answer
    with pytest.raises(client.Failure) as caught:
        api().insert(MAIN, {})
    assert (caught.value.kind, caught.value.wait) == (kind, wait)


@pytest.mark.parametrize(
    ("login", "kind"),
    [
        ((400, {"error": "invalid_grant"}), "chave"),
        ((401, {"error": "invalid_client"}), "chave"),
        ((429, {}), "ritmo"),
        ((500, {}), "fora"),
        ((200, {}), "fora"),
        ((200, b"<html>"), "fora"),
    ],
)
def test_failed_login_never_leaves_a_doubt(server, login, kind):
    server.login = login
    with pytest.raises(client.Failure) as caught:
        api().insert(MAIN, {})
    assert caught.value.kind == kind and len(server.seen) == 1


def test_no_connection_means_nothing_was_sent(settings):
    settings.AI_SIMULATED, settings.GOOGLE_TOKEN_URL = False, "http://127.0.0.1:1/token"
    with pytest.raises(client.Failure) as caught:
        api().events(MAIN)
    assert caught.value.kind == "fora"


def test_real_key_never_leaves_in_simulated_mode(server, settings):
    settings.AI_SIMULATED = True
    api().events(MAIN, timeMin=at(0, 0).isoformat(), timeMax=at(1, 0).isoformat(), maxResults=5)
    assert server.seen == []
