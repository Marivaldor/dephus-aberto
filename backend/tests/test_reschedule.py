"""Pedido ambíguo de remarcação: o servidor mostra opções e só a escolha do dono altera a agenda."""

import json
import re
from datetime import datetime, time, timedelta

import pytest
from django.utils import timezone

from apps.agenda.models import Calendar, Event
from apps.chat import reschedule
from apps.chat.models import ToolCall
from apps.contexts.models import Context
from apps.core.db import data_scope
from apps.policy import gate
from apps.policy.models import ActionRequest
from tests.test_chat import configure, queue
from tests.test_chat_tools import enable, executions, talk

assert queue and executions  # fixtures


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("para as 15h", {15: {15}}),
        ("às 15:30", {15: {15}}),
        ("às três da tarde", {15: {15}}),
        ("às 3", {3: {3, 15}, 15: {3, 15}}),
        ("às 9", {9: {9}}),
        ("às 8 da noite", {20: {20}}),
        ("das 10h para as 14h", {10: {10}, 14: {14}}),
        ("ao meio-dia", {12: {12}}),
        ("amanhã com 2 pessoas", {}),
        ("quinta de tarde", {}),
        ("às 27", {}),
    ],
)
def test_spoken_times(text, expected):
    found = reschedule.spoken_times(text)
    assert {k.hour: {m.hour for m in v} for k, v in found.items()} == expected


def test_half_hours():
    assert time(15, 30) in reschedule.spoken_times("às três e meia da tarde")
    assert time(12, 30) in reschedule.spoken_times("meio-dia e meia")
    assert time(14, 15) in reschedule.spoken_times("14h15")


DAY = timezone.localdate() + timedelta(days=5)


def at(hour, day=DAY, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


def event(owner, context, title, start, hours=1, **fields):
    with data_scope(owner.pk):
        return Event.objects.create(
            owner=owner,
            context=context,
            title=title,
            starts_at=start,
            ends_at=start + timedelta(hours=hours),
            **fields,
        )


def ask(browser, queue, words, **arguments):
    arguments = {"compromisso": "Clara", "dias": [str(DAY)], **arguments}
    # A linha `use` também é do dono: os dígitos vão escapados para não contarem como hora dita.
    line = re.sub(r"\d(?=[\d:]*\"})", lambda m: f"\\u{ord(m[0]):04x}", json.dumps(arguments))
    return talk(browser, queue, f"{words}\nuse remarcar_compromisso {line}")


def choose(browser, call, option):
    return browser.send("post", f"/api/v1/tool-calls/{call['id']}/choose", {"option": option})


@pytest.fixture
def meeting(owner):
    configure(owner)
    return event(owner, enable(owner), "Reunião com a Clara", at(10) - timedelta(days=2))


def test_ambiguous_request_offers_free_times_and_waits(
    signed_in, owner, queue, meeting, executions
):
    event(owner, meeting.context, "Dentista", at(14), 2)
    reply = ask(signed_in, queue, "Remarque a reunião com a Clara para quinta de tarde")
    call = reply["tools"][0]
    assert call["ok"] and call["action"] is None
    starts = [line[1].split(" para ")[1][11:16] for line in call["options"]]
    assert starts == ["13:00", "16:00", "17:00"]
    with data_scope(owner.pk):
        assert not ActionRequest.objects.exists() and not executions
        assert Event.objects.get(pk=meeting.pk).starts_at == meeting.starts_at

    answer = choose(signed_in, call, 1)
    assert answer.status_code == 200 and answer.json()["status"] == "aprovada"
    gate.execute(*executions.pop())
    with data_scope(owner.pk):
        moved = Event.objects.get(pk=meeting.pk)
    assert (moved.starts_at, moved.ends_at) == (at(16), at(17))
    assert choose(signed_in, call, 0).status_code == 400  # uma escolha só
    url = f"/api/v1/conversations/{conversation_of(owner, call)}"
    shown = signed_in.get(url).json()["messages"][-1]["tools"][0]
    assert shown["options"] == [] and shown["action"]["status"] == "concluida"


def conversation_of(owner, call):
    with data_scope(owner.pk):
        return ToolCall.objects.select_related("message").get(pk=call["id"]).message.conversation_id


def test_a_time_the_owner_never_said_is_not_trusted(signed_in, owner, queue, meeting):
    """O modelo inventou 11h: o horário é ignorado e o dono escolhe."""
    call = ask(signed_in, queue, "Remarque a reunião com a Clara para quinta", hora="11:00")
    assert len(call["tools"][0]["options"]) == 4


def test_three_oclock_may_be_two_times(signed_in, owner, queue, meeting):
    options = ask(signed_in, queue, "Passe a Clara para quinta às 3", hora="03:00")["tools"][0][
        "options"
    ]
    assert [o[1].split(" para ")[1][11:16] for o in options] == ["15:00", "03:00"]


def test_same_name_asks_which_one(signed_in, owner, queue, meeting):
    event(owner, meeting.context, "Almoço com Clara", at(12))
    call = ask(signed_in, queue, "Mude a Clara para quinta às 15h", hora="15:00")["tools"][0]
    assert {o[0] for o in call["options"]} == {"Reunião com a Clara", "Almoço com Clara"}


def test_clear_request_becomes_a_single_proposal(signed_in, owner, queue, meeting):
    event(owner, meeting.context, "Dentista", at(15))
    call = ask(signed_in, queue, "Mude a Clara para quinta às 15h", hora="15:00")["tools"][0]
    assert call["options"] == [] and call["action"]["status"] == "pendente"
    assert "Atenção: já há compromisso neste horário." in call["action"]["preview"]


def test_event_that_changed_meanwhile_is_left_alone(signed_in, owner, queue, meeting, executions):
    call = ask(signed_in, queue, "Remarque a Clara para quinta")["tools"][0]
    with data_scope(owner.pk):
        Event.objects.filter(pk=meeting.pk).update(ends_at=meeting.ends_at + timedelta(hours=1))
    assert choose(signed_in, call, 0).status_code == 200
    gate.execute(*executions.pop())
    with data_scope(owner.pk):
        assert Event.objects.get(pk=meeting.pk).starts_at == meeting.starts_at
        assert "Nada foi alterado" in ActionRequest.objects.get().result


def test_refusals(signed_in, owner, queue, meeting):
    def result(words, **arguments):
        call = ask(signed_in, queue, words, **arguments)["tools"][0]
        assert not call["ok"] and call["options"] == []
        return call["result"]

    assert "Nenhum compromisso futuro" in result("Remarque", compromisso="Fulano")
    past = str(timezone.localdate() - timedelta(days=1))
    assert "Não há horário livre" in result("Remarque a Clara", dias=[past])
    with data_scope(owner.pk):
        calendar = Calendar.objects.create(
            owner=owner, context=meeting.context, provider="google", external_id="x"
        )
    event(owner, meeting.context, "Obra", at(9), calendar=calendar, external_id="1")
    assert "Google Agenda" in result("Remarque a obra", compromisso="obra")


def test_other_context_and_stop_are_respected(signed_in, owner, queue, meeting, executions):
    with data_scope(owner.pk):
        work = Context.objects.get(slug="profissional")
    event(owner, work, "Almoço com Clara", at(12))
    call = ask(signed_in, queue, "Remarque a Clara para quinta")["tools"][0]
    assert {o[0] for o in call["options"]} == {"Reunião com a Clara"}
    assert choose(signed_in, call, 9).status_code == 400
    with data_scope(owner.pk):
        gate.stop(owner.pk)
    assert choose(signed_in, call, 0).status_code == 400
    assert not executions
