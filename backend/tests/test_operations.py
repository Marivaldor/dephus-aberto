import pytest
from django.utils import timezone

from apps.ai.models import AISettings
from apps.automations.models import Automation, Run, RunStatus
from apps.chat import stream
from apps.chat.models import Conversation, Message
from apps.chat.models import Status as ChatStatus
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import activate_scope
from apps.operations import services
from apps.policy import gate
from apps.research import services as research
from apps.research import tasks
from apps.research.models import Research

LIST = "/api/v1/operations"


@pytest.fixture
def context(owner):
    activate_scope(owner.pk)
    AISettings.objects.create(owner=owner, primary_model="simulado:fluente")
    Context.objects.filter(slug="pessoal").update(autonomy_level=AutonomyLevel.COPILOT)
    return Context.objects.get(slug="pessoal")


@pytest.fixture
def queue(monkeypatch):
    jobs = []
    monkeypatch.setattr(
        tasks.advance_research, "apply_async", lambda ids, countdown=0: jobs.append(ids)
    )
    return jobs


def items(browser, query=""):
    response = browser.get(f"{LIST}?{query}")
    assert response.status_code == 200, response.content
    return response.json()["items"]


def test_every_kind_appears_and_filters_work(signed_in, owner, context, queue):
    activate_scope(owner.pk)
    plan = signed_in.send(
        "post",
        "/api/v1/contexts/pessoal/plans",
        {"title": "Projeto X", "document": {"stages": [{"id": "e1", "title": "Um"}]}},
    ).json()["id"]
    body = {"question": "Pergunta", "plan": plan}
    signed_in.send("post", "/api/v1/contexts/pessoal/researches", body)
    activate_scope(owner.pk)
    other = Context.objects.get(slug="empresa")
    common = {"owner": owner, "context": other}
    automation = Automation.objects.create(name="Fluxo", trigger={}, actions=[], **common)
    now = timezone.now()
    Run.objects.create(
        automation=automation,
        key="k",
        due_at=now,
        finished_at=now,
        status=RunStatus.RETRY,
        **common,
    )
    gate.propose(
        context,
        "tarefas.criar",
        {"titulo": "T", "notas": "", "prazo": None},
        summary="Criar T",
        preview=["T"],
        source="teste",
    )
    assert {i["kind"] for i in items(signed_in)} == {"pesquisa", "automacao", "acao"}
    assert [i["title"] for i in items(signed_in, "context=empresa")] == ["Fluxo"]
    [found] = items(signed_in, f"project={plan}")
    assert found["title"] == "Pergunta" and found["project"]["title"] == "Projeto X"
    assert [i["kind"] for i in items(signed_in, "kind=acao&state=abertas")] == ["acao"]
    assert signed_in.get(f"{LIST}?kind=zz").status_code == 400
    run = next(i for i in items(signed_in) if i["kind"] == "automacao")
    path = f"{LIST}/automacao/{run['id']}"
    assert signed_in.send("post", f"{path}/cancelar").json()["state"] == "cancelada"
    assert signed_in.send("post", f"{path}/cancelar").status_code == 400
    assert signed_in.send("post", f"{path}/apagar").status_code == 404
    action = items(signed_in, "kind=acao")[0]
    signed_in.send("post", f"{LIST}/acao/{action['id']}/cancelar")
    assert items(signed_in, "kind=acao")[0]["status"] == "Recusada"


def test_cancel_goes_from_requested_to_confirmed(signed_in, owner, context, queue):
    created = signed_in.send(
        "post", "/api/v1/contexts/pessoal/researches", {"question": "Pergunta"}
    ).json()
    path = f"{LIST}/pesquisa/{created['id']}"
    research.advance(*queue.pop())
    assert signed_in.get(path).json()["state"] == "aguardando"
    approve = f"/api/v1/researches/{created['id']}/approve"
    signed_in.send("post", approve, {"searches": ["um", "dois"]})
    research.advance(*queue.pop())
    asked = signed_in.send("post", f"{path}/cancelar").json()
    assert asked["state"] == "parando" and asked["can"] == []
    assert asked["status"] == "Cancelamento solicitado"
    while queue:
        research.advance(*queue.pop())
    ended = signed_in.get(path).json()
    assert ended["state"] == "cancelada" and "1 busca(s) já tinham" in ended["result"]
    assert ended["finished_at"] and float(ended["cost_usd"]) > 0 and ended["calls"] == 2
    assert [s["status"] for s in ended["steps"]] == ["feita", "pendente"]
    texts = [event["text"] for event in ended["events"]]
    assert "Você pediu o cancelamento." in texts and texts[-1].startswith("Cancelada.")
    assert items(signed_in)[0]["state"] == "cancelada"  # reabrir mostra o mesmo


def test_chat_stop_shows_request_before_confirmation(signed_in, owner, context):
    activate_scope(owner.pk)
    common = {"owner": owner, "context": context}
    conversation = Conversation.objects.create(title="Conversa", **common)
    message = Message.objects.create(
        conversation=conversation, role="assistant", status=ChatStatus.RUNNING, **common
    )
    path = f"{LIST}/chat/{message.pk}"
    assert signed_in.get(path).json()["can"] == ["cancelar"]
    assert signed_in.send("post", f"{path}/cancelar").json()["state"] == "parando"
    stream.client().delete(f"chat:stop:{message.pk}")
    activate_scope(owner.pk)
    Message.objects.update(status=ChatStatus.STOPPED, finished_at=timezone.now())
    assert signed_in.get(path).json()["state"] == "cancelada"
    assert signed_in.send("post", f"{path}/cancelar").status_code == 400


def test_other_owner_sees_nothing(signed_in, owner, other_user, context, queue):
    signed_in.send("post", "/api/v1/contexts/pessoal/researches", {"question": "Minha"})
    activate_scope(other_user.pk)
    assert not Research.objects.exists()
    assert services.listing(days=7, context="", kind="", project="", state="") == []


def test_health_shows_queue_and_worker(signed_in):
    services.pulse()
    health = signed_in.get(LIST).json()["health"]
    assert health["worker_seen"] and health["queue"] is not None and health["stopped"] is False
