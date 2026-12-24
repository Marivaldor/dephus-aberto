from datetime import date, datetime, timedelta

import pytest
from django.utils import timezone

from apps.agenda.models import Event
from apps.ai.models import AISettings
from apps.audit.models import AuditEvent
from apps.contexts.models import Context
from apps.core.db import activate_scope
from apps.planning import forecast, tasks
from apps.planning.document import Invalid, parse
from apps.planning.models import Plan
from apps.policy import gate
from apps.todo.models import Task

LIST = "/api/v1/contexts/pessoal/plans"


def item(key, title, stage="e1", **fields):
    return {"id": key, "stage": stage, "title": title, **fields}


# 2 de março de 2026 é uma segunda-feira.
DOCUMENT = {
    "goal": "Implantar o sistema",
    "stages": [{"id": "e1", "title": "Preparação"}, {"id": "e2", "title": "Implantação"}],
    "items": [
        item("a1", "Instalar", start="2026-03-02", due="2026-03-04", responsible="Ana"),
        item("a2", "Migrar dados", start="2026-03-05", due="2026-03-06", after=["a1"]),
        item("a3", "Treinar", "e2", due="2026-03-10", after=["a2"], hours=8),
        item("a4", "Documentar", "e2", after=["a2"]),
        item("a5", "Divulgar", "e2", start="2026-03-23", due="2026-03-24", after=["a3"]),
        item("a6", "Comprar café", due="2026-03-05"),
    ],
}


def test_delay_shows_only_what_is_affected_and_keeps_unknowns_open():
    found = forecast.delay(parse(DOCUMENT), set(), "a1", 3)
    moved = {line["id"]: (line["start"]["to"], line["due"]["to"]) for line in found.changes}
    assert moved == {
        "a1": (date(2026, 3, 5), date(2026, 3, 9)),
        "a2": (date(2026, 3, 10), date(2026, 3, 11)),
        "a3": (None, date(2026, 3, 13)),  # 8 horas em 2 dias, depois da migração
    }
    assert [line["title"] for line in found.unknown] == ["Documentar"]
    assert found.changes[0]["responsible"] == "Ana" and found.changes[1]["responsible"] == ""
    assert found.finish == (date(2026, 3, 24), date(2026, 3, 24))  # a folga absorveu o atraso


def test_delay_of_a_stage_ignores_finished_items():
    found = forecast.delay(parse(DOCUMENT), {"a1"}, "e1", 1)
    assert {line["id"] for line in found.changes} == {"a2", "a3", "a6"}
    with pytest.raises(Invalid):
        forecast.delay(parse(DOCUMENT), {"a1", "a2", "a6"}, "e1", 1)


def test_unknown_item_in_the_middle_passes_the_delay_on():
    document = {
        "stages": [{"id": "e1", "title": "Única"}],
        "items": [
            item("a1", "Um", due="2026-03-02"),
            item("a2", "Dois", after=["a1"]),
            item("a3", "Três", start="2026-03-03", due="2026-03-03", after=["a2"]),
        ],
    }
    found = forecast.delay(parse(document), set(), "a1", 5)
    assert [line["id"] for line in found.changes] == ["a1", "a3"]
    assert found.changes[1]["due"]["to"] == date(2026, 3, 10)
    assert [line["id"] for line in found.unknown] == ["a2"]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"items": [item("a1", "Um", after=["a2"]), item("a2", "Dois", after=["a1"])]}, "circular"),
        ({"items": [item("a1", "Um", after=["zz"])]}, "não existe"),
        ({"items": [item("a1", "Um", "e9")]}, "etapa que não existe"),
        ({"items": [item("a1", "Um"), item("a1", "Dois")]}, "repetidos"),
        ({"items": [item("a1", "Um", start="2026-03-05", due="2026-03-02")]}, "antes de começar"),
        ({"items": [item("a1", "")]}, "Atividade 1 title: não pode ficar vazio"),
        ({"stages": []}, "pelo menos um item"),
        ({"comando": "rm"}, "este campo não existe"),
    ],
)
def test_invalid_plans_are_explained(change, expected):
    with pytest.raises(Invalid, match=expected):
        parse(DOCUMENT | change)


def at(day, hour, minute=0):
    zone = timezone.get_current_timezone()
    return datetime(2026, 3, day, hour, minute, tzinfo=zone)


def test_blocks_respect_agenda_capacity_priority_and_dependencies():
    document = parse(
        {
            "capacity": 4,
            "stages": [{"id": "e1", "title": "Única"}],
            "items": [
                item("a1", "Base", hours=3),
                item("a2", "Depois", hours=1, after=["a1"], priority="alta"),
                item("a3", "Longa", hours=60, due="2026-03-04"),
                item("a4", "Sem estimativa"),
            ],
        }
    )
    busy = [(at(2, 9), at(2, 10, 30))]
    found = forecast.work_blocks(document, set(), {}, busy, at(2, 8, 10))
    first = [(b["id"], b["starts_at"], b["ends_at"]) for b in found["blocks"][:4]]
    assert first == [
        ("a3", at(2, 10, 30), at(2, 12)),  # mesma prioridade, prazo mais próximo
        ("a3", at(2, 13), at(2, 15)),
        ("a3", at(2, 15), at(2, 15, 30)),
        ("a3", at(3, 9), at(3, 11)),
    ]
    assert found["no_estimate"] == ["Sem estimativa"] and found["late"] == ["Longa"]
    assert set(found["unplaced"]) == {"Base", "Depois", "Longa"}
    alone = forecast.work_blocks(document, {"a3"}, {"a1": 1}, busy, at(2, 8, 10))
    assert [b["id"] for b in alone["blocks"]] == ["a1", "a1", "a2"]


def create(browser, document=DOCUMENT, title="Implantação"):
    response = browser.send("post", LIST, {"title": title, "document": document})
    assert response.status_code == 201, response.content
    return response.json()


def test_apply_only_the_selected_changes_and_keep_the_previous_version(signed_in, owner):
    plan = create(signed_in)
    path = f"/api/v1/plans/{plan['id']}"
    made = signed_in.send("post", f"{path}/tasks", {"version": 1, "items": ["a1", "a2"]}).json()
    assert set(made["tasks"]) == {"a1", "a2"}
    ask = {"version": 1, "target": "a1", "workdays": 3}
    proposal = signed_in.send("post", f"{path}/delay", ask).json()
    assert [line["id"] for line in proposal["changes"]] == ["a1", "a2", "a3"]
    assert signed_in.get(path).json()["version"] == 1  # propor não grava
    for bad in ([], ["a5"], ["a1", "zz"]):
        assert signed_in.send("post", f"{path}/delay", ask | {"apply": bad}).status_code == 400
    applied = signed_in.send("post", f"{path}/delay", ask | {"apply": ["a1"]}).json()
    items = {i["id"]: i for i in applied["document"]["items"]}
    assert applied["version"] == 2 and items["a1"]["due"] == "2026-03-09"
    assert items["a2"]["due"] == "2026-03-06" and items["a4"]["due"] is None
    assert "Migrar dados começa antes de Instalar terminar." in applied["problems"]
    activate_scope(owner.pk)
    assert Task.objects.get(title="Instalar").due_date == date(2026, 3, 9)
    assert Task.objects.get(title="Migrar dados").due_date == date(2026, 3, 6)
    old = signed_in.get(f"{path}/versions/1").json()["document"]
    assert next(i for i in old["items"] if i["id"] == "a1")["due"] == "2026-03-04"
    again = signed_in.send("post", f"{path}/delay", ask | {"apply": ["a1"]})
    assert again.status_code == 409  # clique repetido ou tela antiga


def test_progress_follows_the_task_both_ways(signed_in, owner):
    plan = create(signed_in)
    path = f"/api/v1/plans/{plan['id']}"
    signed_in.send("post", f"{path}/tasks", {"version": 1, "items": ["a1"]})
    signed_in.send("post", f"{path}/tasks", {"version": 1, "items": ["a1"]})
    activate_scope(owner.pk)
    task = Task.objects.get()  # repetir não duplica
    signed_in.send("post", f"{path}/progress", {"item": "a1", "status": "feita"})
    activate_scope(owner.pk)
    task.refresh_from_db()
    assert task.done_at
    signed_in.send("patch", f"/api/v1/tasks/{task.pk}", {"done": False})
    assert "a1" not in signed_in.get(path).json()["progress"]
    unknown = signed_in.send("post", f"{path}/progress", {"item": "zz", "status": "feita"})
    assert unknown.status_code == 400


def test_blocks_become_events_once_and_only_in_free_time(signed_in, owner):
    day = forecast.shift(timezone.localdate(), 1)
    document = {
        "stages": [{"id": "e1", "title": "Única"}],
        "items": [item("a1", "Estudar", hours=3, start=day.isoformat())],
    }
    plan = create(signed_in, document)
    path = f"/api/v1/plans/{plan['id']}/blocks"
    activate_scope(owner.pk)
    zone = timezone.get_current_timezone()
    nine = datetime(day.year, day.month, day.day, 9, tzinfo=zone)
    other = Context.objects.get(slug="empresa")
    Event.objects.create(
        owner=owner,
        context=other,
        title="Fornecedor secreto",
        starts_at=nine,
        ends_at=nine + timedelta(hours=1),
    )
    found = signed_in.get(path)
    assert "secreto" not in found.content.decode()
    blocks = [{k: b[k] for k in ("id", "starts_at", "ends_at")} for b in found.json()["blocks"]]
    assert datetime.fromisoformat(blocks[0]["starts_at"]) == nine + timedelta(hours=1)
    clash = [{"id": "a1", "starts_at": nine.isoformat(), "ends_at": blocks[0]["starts_at"]}]
    assert signed_in.send("post", path, {"version": 1, "blocks": clash}).status_code == 409
    body = {"version": 1, "blocks": blocks}
    assert signed_in.send("post", path, body).json() == {"created": len(blocks)}
    assert signed_in.send("post", path, body).status_code == 409  # clique repetido
    assert signed_in.get(path).json()["blocks"] == []  # as horas já estão na agenda
    activate_scope(owner.pk)
    assert Event.objects.filter(title="Estudar").count() == len(blocks)


def test_edit_makes_a_version_and_old_screen_is_refused(signed_in):
    plan = create(signed_in)
    path = f"/api/v1/plans/{plan['id']}"
    changed = DOCUMENT | {"goal": "Outro"}
    body = {"title": "Novo nome", "document": changed, "version": 1}
    assert signed_in.send("put", path, body).json()["version"] == 2
    assert signed_in.send("put", path, body).status_code == 409
    same = signed_in.send("put", path, body | {"version": 2}).json()
    assert same["version"] == 2 and len(same["versions"]) == 2


def test_plan_belongs_to_its_owner_and_audit_has_no_content(signed_in, owner, other_user):
    plan = create(signed_in)
    activate_scope(other_user.pk)
    assert not Plan.objects.exists()
    assert signed_in.get("/api/v1/contexts/empresa/plans").json() == []
    assert signed_in.send("delete", f"/api/v1/plans/{plan['id']}").status_code == 204
    activate_scope(owner.pk)
    events = AuditEvent.objects.filter(action__startswith="plano.")
    assert events.count() == 2 and "Instalar" not in str(list(events.values()))


def test_draft_is_only_a_draft(signed_in, owner):
    path = f"{LIST}/draft"
    activate_scope(owner.pk)
    AISettings.objects.create(owner=owner, primary_model="simulado:fluente")
    text = {"text": "Trocar o roteador do escritório"}
    draft = signed_in.send("post", path, text).json()["id"]
    found = signed_in.get(f"/api/v1/plans/drafts/{draft}").json()
    if found["status"] == "pendente":
        context = Context.objects.get(slug="pessoal")
        tasks.write_draft(str(owner.pk), str(context.pk), draft)
        found = signed_in.get(f"/api/v1/plans/drafts/{draft}").json()
    assert found["status"] == "pronto", found
    assert found["document"]["goal"] == "Trocar o roteador do escritório"
    assert found["document"]["items"][2]["hours"] is None
    assert signed_in.get(LIST).json() == []
    activate_scope(owner.pk)
    gate.stop(owner.pk)
    assert signed_in.send("post", path, text).status_code == 400
