from datetime import datetime, time, timedelta
from types import SimpleNamespace

import pytest
from django.db import DatabaseError
from django.utils import timezone

from apps.agenda.models import Event
from apps.briefing import services
from apps.briefing.models import Briefing, BriefingItem, BriefingSettings, Nature, Section
from apps.contexts.models import Context
from apps.core.db import activate_scope, data_scope
from apps.heartbeat.models import HeartbeatRun
from apps.memory.models import Kind as MemoryKind
from apps.memory.models import MemoryItem
from apps.notifications.models import Hold, Notification
from apps.policy import gate
from apps.todo.models import Task


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Meio-dia de um dia fixo no fuso de São Paulo."""
    state = SimpleNamespace(now=at(12))
    monkeypatch.setattr("django.utils.timezone.now", lambda: state.now)
    return state


def at(hour, minute=0, day=9):
    return timezone.make_aware(datetime(2026, 12, day, hour, minute))


def context(owner, slug="pessoal"):
    activate_scope(owner.pk)
    return Context.objects.get(slug=slug)


def event(owner, title, start, end, slug="pessoal", **fields):
    where = context(owner, slug)
    return Event.objects.create(
        owner=owner, context=where, title=title, starts_at=start, ends_at=end, **fields
    )


def task(owner, title, slug="pessoal", **fields):
    return Task.objects.create(owner=owner, context=context(owner, slug), title=title, **fields)


def generate(owner):
    activate_scope(owner.pk)
    return services.generate(owner.pk)


def items(briefing, section):
    return list(briefing.items.filter(section=section))


def source(briefing, key):
    return next(s for s in briefing.sources if s["key"] == key)


def schedule(owner, **fields):
    activate_scope(owner.pk)
    BriefingSettings.objects.create(owner=owner, enabled=True, **fields)


def notices(owner):
    activate_scope(owner.pk)
    return Notification.objects.filter(source=services.SOURCE)


def broken(day):
    raise DatabaseError("fonte fora do ar")


# Critério de aceite do F01


def test_acceptance_conflict_pending_task_and_unavailable_source(owner, monkeypatch):
    event(owner, "Dentista", at(14), at(15))
    event(owner, "Entrega do móvel", at(14, 30), at(16))
    task(owner, "Trocar o filtro", due_date=at(12, day=20).date())
    monkeypatch.setitem(services.READERS, "decisoes", broken)

    first = generate(owner)
    [conflict] = items(first, Section.CONFLICT)
    assert "Dentista" in conflict.title and "Entrega do móvel" in conflict.title
    assert conflict.detail == "Das 14:30 às 15:00."
    [pending] = items(first, Section.PENDING)
    assert pending.title == "Trocar o filtro" and "sem responsável" in pending.detail
    assert source(first, "decisoes")["state"] == "indisponivel"
    assert source(first, "agenda")["state"] == "ok"

    second = generate(owner)
    assert second.pk == first.pk and Briefing.objects.count() == 1
    assert len(items(second, Section.CONFLICT)) == 1
    assert Event.objects.count() == 2 and Task.objects.count() == 1


def test_a_database_failure_in_one_source_keeps_the_others(owner, monkeypatch):
    task(owner, "Pagar boleto", due_date=at(12).date())
    monkeypatch.setitem(services.READERS, "agenda", lambda day: Event.objects.raw("SELECT erro"))
    briefing = generate(owner)
    assert [i.title for i in items(briefing, Section.ACTION)] == ["Pagar boleto"]
    assert source(briefing, "agenda")["state"] == "indisponivel"
    assert briefing.free == [] and not items(briefing, Section.FOCUS)  # sem agenda, não afirma


# Conteúdo


def test_conflict_between_contexts_does_not_reveal_the_other_event(owner):
    event(owner, "Consulta particular", at(14), at(15))
    event(owner, "Reunião de resultados", at(14), at(15), slug="profissional")
    briefing = generate(owner)
    with data_scope(owner.pk, context(owner, "profissional").pk):
        texts = [f"{i.title} {i.detail}" for i in BriefingItem.objects.filter(briefing=briefing)]
    assert any("Reunião de resultados coincide" in t for t in texts)
    assert not any("Consulta particular" in t for t in texts)


def test_back_to_back_events_are_not_a_conflict(owner):
    event(owner, "A", at(14), at(15))
    event(owner, "B", at(15), at(16))
    assert not items(generate(owner), Section.CONFLICT)


def test_free_time_and_focus_are_suggestions(owner):
    event(owner, "Dentista", at(13), at(14))
    event(owner, "Mercado", at(14, 20), at(15))
    task(owner, "Pagar boleto", due_date=at(12, day=7).date(), responsible="Eu")
    briefing = generate(owner)
    hours = [
        [f"{timezone.localtime(datetime.fromisoformat(m)):%H:%M}" for m in s] for s in briefing.free
    ]
    assert hours == [["12:00", "13:00"], ["15:00", "18:00"]]  # 20 minutos não contam
    [focus] = items(briefing, Section.FOCUS)
    assert focus.nature == Nature.SUGGESTED and focus.title == "12:00 às 13:00: Pagar boleto"
    [action] = items(briefing, Section.ACTION)
    assert "atrasada desde 07/12/2026" in action.detail and "sem" not in action.detail


def test_meeting_brings_related_task_and_decision_of_the_same_context(owner):
    event(owner, "Reunião sobre a reforma", at(14), at(15), confirmed=False)
    task(owner, "Orçamento da reforma")
    task(owner, "Reforma do escritório", slug="empresa")
    MemoryItem.objects.create(
        owner=owner,
        context=context(owner),
        kind=MemoryKind.DECISION,
        text="A reforma começa em janeiro",
        created_at=at(10, day=8),
    )
    [meeting] = items(generate(owner), Section.MEETING)
    assert "a confirmar" in meeting.detail and "pede preparação" in meeting.detail
    texts = " ".join(r["text"] for r in meeting.related)
    assert "Orçamento da reforma" in texts and "começa em janeiro" in texts
    assert "escritório" not in texts


def test_event_crossing_midnight_in_sao_paulo(owner):
    event(owner, "Voo", at(23, day=8), at(1))
    event(owner, "Amanhã cedo", at(0, 30, day=10), at(1, day=10))
    event(owner, "Fim da noite", at(23), at(23, 30))  # já é dia 10 em UTC
    titles = [i.title for i in items(generate(owner), Section.MEETING)]
    assert len(titles) == 2 and "Voo" in titles[0] and "Fim da noite" in titles[1]


def test_monitoring_without_a_recent_round_is_outdated(owner):
    assert source(generate(owner), "monitoramento")["state"] == "desatualizada"
    HeartbeatRun.objects.create(owner=owner)
    assert source(generate(owner), "monitoramento")["state"] == "vazia"


# Agendamento


def test_schedule_runs_once_a_day(owner, clock):
    assert not services.run_scheduled(owner.pk)  # nasce desligado
    schedule(owner)
    clock.now = at(7, 29)
    assert not services.run_scheduled(owner.pk)
    clock.now = at(7, 30)
    assert services.run_scheduled(owner.pk)
    clock.now = at(7, 31)
    assert not services.run_scheduled(owner.pk)
    assert notices(owner).count() == 1
    clock.now = at(9, day=10)  # estava desligado às 7h30: gera ao voltar
    assert services.run_scheduled(owner.pk)
    assert notices(owner).count() == 2
    assert Briefing.objects.get().date == clock.now.date()


def test_asking_by_hand_does_not_consume_the_schedule(owner, clock):
    schedule(owner)
    clock.now = at(7)
    generate(owner)
    clock.now = at(7, 30)
    assert services.run_scheduled(owner.pk)
    generate(owner)
    assert not services.run_scheduled(owner.pk)
    assert notices(owner).count() == 1


def test_schedule_respects_silence_and_general_stop(owner, clock):
    schedule(owner, time=time(6, 0))
    gate.stop(owner.pk)
    clock.now = at(6)
    assert not services.run_scheduled(owner.pk)
    gate.resume(owner.pk)
    assert services.run_scheduled(owner.pk)
    assert notices(owner).get().hold == Hold.QUIET


# API


def test_api_generates_and_shows_the_same_summary(signed_in, owner):
    assert signed_in.get("/api/v1/briefing").json()["today"] is None
    task(owner, "Sem prazo nem dono")
    today = signed_in.send("post", "/api/v1/briefing").json()["today"]
    [section] = today["sections"]
    assert section["key"] == "pendencia"
    assert section["items"][0]["detail"] == "Pessoal, sem responsável, sem prazo"
    assert signed_in.get("/api/v1/briefing").json()["today"] == today


def test_api_settings(signed_in):
    path = "/api/v1/briefing/settings"
    assert signed_in.get("/api/v1/briefing").json()["settings"]["enabled"] is False
    assert signed_in.send("patch", path, {"enabled": True, "time": "06:45"}).status_code == 200
    saved = signed_in.get("/api/v1/briefing").json()["settings"]
    assert saved["enabled"] is True and saved["time"].startswith("06:45")
    assert signed_in.send("patch", path, {"work_end": "07:00"}).status_code == 400


def test_another_person_sees_nothing(owner, other_user):
    event(owner, "Dentista", at(14), at(14) + timedelta(hours=1))
    generate(owner)
    activate_scope(other_user.pk)
    assert not Briefing.objects.exists() and not BriefingItem.objects.exists()
