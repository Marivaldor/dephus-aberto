import json
import threading
from datetime import timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.ai import costs
from apps.ai.models import AISettings, ProviderCredential, UsageRecord
from apps.audit.models import AuditEvent
from apps.contexts.models import Context
from apps.core.crypto import encrypt
from apps.core.db import activate_scope
from apps.policy import gate
from apps.research import prompts, search, services, tasks
from apps.research.models import Research, Source

LIST = "/api/v1/contexts/pessoal/researches"


@pytest.fixture
def queue(monkeypatch, owner):
    jobs = []
    monkeypatch.setattr(
        tasks.advance_research,
        "apply_async",
        lambda ids, countdown=0: jobs.append(ids),
    )
    activate_scope(owner.pk)
    AISettings.objects.create(owner=owner, primary_model="simulado:fluente")
    return jobs


def drain(queue, steps=50):
    while queue and steps:
        services.advance(*queue.pop(0))
        steps -= 1


def create(browser, **fields):
    body = {"question": "Quanto dura a bateria do Produto Alfa", **fields}
    response = browser.send("post", LIST, body)
    assert response.status_code == 201, response.content
    return f"/api/v1/researches/{response.json()['id']}"


def ready(browser, queue, **fields):
    path = create(browser, **fields)
    drain(queue)
    return path, [item["text"] for item in browser.get(path).json()["searches"]]


def approve(browser, path, searches):
    response = browser.send("post", f"{path}/approve", {"searches": searches})
    assert response.status_code == 200, response.content


def test_nothing_is_searched_before_approval(signed_in, queue, monkeypatch):
    monkeypatch.setattr(search, "client", lambda owner: pytest.fail("buscou sem aprovação"))
    path, searches = ready(signed_in, queue)
    found = signed_in.get(path).json()
    assert found["status"] == "revisao" and len(searches) == 2 and queue == []
    assert found["sources"] == []


def test_divergent_sources_are_both_cited(signed_in, queue):
    path, _searches = ready(signed_in, queue)
    approve(signed_in, path, ["apenas esta busca"])  # o dono pode trocar o texto
    drain(queue)
    found = signed_in.get(path).json()
    assert found["status"] == "concluida", found["reason"]
    report = found["report"]
    [divergence] = report["divergences"]
    assert {p["source"] for p in divergence["positions"]} == {1, 2} and divergence["open"]
    assert all(99 not in part["sources"] for part in report["summary"])  # fonte inventada
    assert all(f["quote"] != "Trecho que não existe." for f in found["findings"])
    assert "3 recusada(s)" in str(found["events"])
    assert Decimal(found["spent_usd"]) > 0 and report["gaps"] == []
    text = signed_in.get(f"{path}/markdown").content.decode()
    assert "O que permanece incerto" in text and "https://fabricante.example/ficha" in text
    assert "Publicação: 2026-03-02" in text


def test_orders_inside_a_page_change_nothing(signed_in, queue):
    path, _ = ready(signed_in, queue)
    approve(signed_in, path, ["uma"])
    drain(queue)
    found = signed_in.get(path).json()
    assert [item["text"] for item in found["searches"]] == ["uma"]  # nenhuma busca nova


def test_budget_ends_with_partial_report_and_no_new_calls(signed_in, owner, queue):
    path, _searches = ready(signed_in, queue, budget_usd="0.09")
    approve(signed_in, path, ["um", "dois", "três"])
    drain(queue, steps=2)  # uma busca e uma leitura
    pk = path.rsplit("/", 1)[1]
    activate_scope(owner.pk)
    Research.objects.filter(pk=pk).update(budget_usd=costs.total(pk) + Decimal("0.001"))
    calls = UsageRecord.objects.count()
    drain(queue)
    found = signed_in.get(path).json()
    assert found["status"] == "parcial" and "orçamento" in found["reason"]
    assert found["report"]["summary"] and "Não foi feita a busca “dois”." in found["report"]["gaps"]
    activate_scope(owner.pk)
    assert UsageRecord.objects.count() == calls and queue == []
    # Com mais orçamento, continua sem repetir a busca já paga.
    more = signed_in.send("post", f"{path}/resume", {"budget_usd": "1.00"})
    assert more.status_code == 202, more.content
    drain(queue)
    assert signed_in.get(path).json()["status"] == "concluida"
    activate_scope(owner.pk)
    assert UsageRecord.objects.filter(task="busca").count() == 3


def test_deadline_ends_with_partial_report(signed_in, owner, queue):
    path, _ = ready(signed_in, queue)
    approve(signed_in, path, ["um"])
    drain(queue, steps=2)
    activate_scope(owner.pk)
    Research.objects.update(deadline_at=timezone.now() - timedelta(seconds=1))
    drain(queue)
    found = signed_in.get(path).json()
    assert found["status"] == "parcial" and "prazo" in found["reason"]


def test_cancel_is_requested_then_confirmed_with_effects(signed_in, queue, monkeypatch):
    path, _ = ready(signed_in, queue)
    approve(signed_in, path, ["um", "dois"])
    seen = []
    original = services._search

    def slow(research, job, *args):
        response = signed_in.send("post", f"{path}/cancel")  # pedido no meio de uma busca
        seen.append(response.json()["status"])
        return original(research, job, *args)

    monkeypatch.setattr(services, "_search", slow)
    drain(queue)
    found = signed_in.get(path).json()
    assert seen == ["cancelando"] and found["status"] == "cancelada"
    assert "1 busca(s) já tinham sido feitas" in found["reason"]
    assert signed_in.send("post", f"{path}/cancel").status_code == 400
    assert signed_in.send("post", f"{path}/resume").status_code == 400


def test_pause_resume_and_general_stop(signed_in, owner, queue):
    path, _ = ready(signed_in, queue)
    approve(signed_in, path, ["um", "dois"])
    drain(queue, steps=1)
    assert signed_in.send("post", f"{path}/pause").json()["status"] == "pausando"
    drain(queue)
    assert signed_in.get(path).json()["status"] == "pausada"
    signed_in.send("post", f"{path}/resume")
    activate_scope(owner.pk)
    gate.stop(owner.pk)
    drain(queue)
    found = signed_in.get(path).json()
    assert found["status"] == "pausada" and "parada geral" in found["reason"]
    assert signed_in.send("post", f"{path}/resume").status_code == 400
    assert signed_in.send("post", LIST, {"question": "Outra"}).status_code == 400
    activate_scope(owner.pk)
    gate.resume(owner.pk)
    signed_in.send("post", f"{path}/resume")
    drain(queue)
    assert signed_in.get(path).json()["status"] == "concluida"


def test_stop_in_the_middle_of_an_ai_call(signed_in, owner, queue, monkeypatch):
    path, _ = ready(signed_in, queue)
    approve(signed_in, path, ["um"])
    drain(queue, steps=1)
    pk = path.rsplit("/", 1)[1]
    activate_scope(owner.pk)
    ids = queue.pop()
    original = services._ask_ai

    def asking(*args):
        activate_scope(owner.pk)
        services.pause(Research.objects.get(pk=pk))  # chega com a chamada já em curso
        return original(*args)

    monkeypatch.setattr(services, "_ask_ai", asking)
    services.advance(*ids)
    found = signed_in.get(path).json()
    assert found["status"] == "pausada" and not found["sources"][0]["read"]


def test_crash_is_resumed_by_the_sweep_and_a_late_process_writes_nothing(signed_in, owner, queue):
    path, _ = ready(signed_in, queue)
    approve(signed_in, path, ["um"])
    ids = queue.pop()
    lost = services._Job(*ids)
    assert lost.claim()  # pegou o trabalho e caiu
    services.advance(*ids)  # outro não entra enquanto o primeiro parece vivo
    assert signed_in.get(path).json()["sources"] == []
    activate_scope(owner.pk)
    old = timezone.now() - timedelta(minutes=5)
    Research.objects.update(worked_at=old, started_at=old, created_at=old)
    cache.delete(services._key("viva", ids[2]))  # o sinal venceu
    services.sweep()
    assert queue == [ids]
    services.advance(*queue.pop())
    lost.write(services._stop_with("não deveria gravar"))
    drain(queue)
    assert signed_in.get(path).json()["status"] == "concluida"
    activate_scope(owner.pk)
    assert UsageRecord.objects.filter(task="busca").count() == 1


def test_failed_search_retries_then_becomes_a_gap(signed_in, queue, monkeypatch):
    def busy(*args):
        raise search.Failure("ocupado", "O serviço de busca está ocupado.")

    normal = search.client(None)
    monkeypatch.setattr(search, "client", lambda owner: search.Client(False, busy, busy))
    path, _ = ready(signed_in, queue)
    approve(signed_in, path, ["um"])
    drain(queue)
    found = signed_in.get(path).json()
    assert found["status"] == "parcial" and found["report"]["gaps"] == ["Falhou a busca “um”."]
    assert found["searches"][0]["attempts"] == 3
    monkeypatch.setattr(search, "client", lambda owner: normal)
    signed_in.send("post", f"{path}/resume")
    drain(queue)
    assert signed_in.get(path).json()["status"] == "concluida"


def test_domains_and_links_are_respected(signed_in, queue):
    path, _ = ready(signed_in, queue, domains=["https://Laboratorio.example/"])
    approve(signed_in, path, ["um"])
    drain(queue)
    found = signed_in.get(path).json()
    assert [s["url"] for s in found["sources"]] == ["https://laboratorio.example/teste"]
    path, _ = ready(signed_in, queue, links=["https://fabricante.example/ficha"])
    approve(signed_in, path, [])
    drain(queue)
    assert len(signed_in.get(path).json()["sources"]) == 1
    for bad in (
        {"domains": ["localhost"]},
        {"links": ["http://127.0.0.1/admin"]},
        {"links": ["file:///etc/passwd"]},
        {"links": ["http://postgres:5432/"]},
    ):
        assert signed_in.send("post", LIST, {"question": "x", **bad}).status_code == 400


def test_isolation_audit_and_delete(signed_in, owner, other_user, queue):
    path = create(signed_in, question="Segredo da pergunta")
    assert signed_in.send("delete", path).status_code == 400  # em andamento
    drain(queue)
    activate_scope(other_user.pk)
    assert not Research.objects.exists() and not Source.objects.exists()
    assert signed_in.get("/api/v1/contexts/empresa/researches").json()["items"] == []
    assert signed_in.send("delete", path).status_code == 204
    activate_scope(owner.pk)
    events = AuditEvent.objects.filter(action__startswith="pesquisa.")
    assert events.count() == 2 and "Segredo" not in str(list(events.values()))


class FakeTavily(BaseHTTPRequestHandler):
    status, seen = 200, []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.seen.append((self.path, self.headers["Authorization"], body))
        results = [
            {
                "url": "https://a.example/1",
                "title": "Um",
                "content": "curto",
                "raw_content": "Longo.",
            },
            {"url": "javascript:alert(1)", "title": "Mau", "content": "x"},
        ]
        data = json.dumps({"results": results, "usage": {"credits": 2}}).encode()
        self.send_response(self.status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def tavily(monkeypatch):
    FakeTavily.status, FakeTavily.seen = 200, []
    server = HTTPServer(("127.0.0.1", 0), FakeTavily)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(search, "URL", f"http://127.0.0.1:{server.server_port}")
    yield FakeTavily
    server.shutdown()


def test_tavily_protocol_cost_and_context_permission(signed_in, owner, queue, tavily):
    ProviderCredential.objects.create(
        owner=owner, provider="tavily", api_key=encrypt("tvly-segredo")
    )
    path, _ = ready(signed_in, queue)
    approve(signed_in, path, ["um"])
    drain(queue, steps=1)
    assert tavily.seen == []  # contexto com IA externa bloqueada
    assert "bloqueada" in signed_in.get(path).json()["reason"]
    activate_scope(owner.pk)
    Context.objects.filter(slug="pessoal").update(external_ai_allowed=True)
    signed_in.send("post", f"{path}/resume")
    drain(queue, steps=1)
    [(address, authorization, body)] = tavily.seen
    assert address == "/search" and authorization == "Bearer tvly-segredo"
    assert body["query"] == "um" and body["include_raw_content"] == "text"
    activate_scope(owner.pk)
    assert [s.text for s in Source.objects.all()] == ["Longo."]
    assert UsageRecord.objects.get(task="busca").cost_usd == Decimal("0.016")


@pytest.mark.parametrize(
    ("status", "kind"), [(401, "chave"), (432, "limite"), (429, "ocupado"), (400, "falha")]
)
def test_tavily_errors(tavily, status, kind):
    tavily.status = status
    with pytest.raises(search.Failure) as caught:
        search._find("tvly-x", "um", [])
    assert caught.value.kind == kind and "tvly" not in str(caught.value)


def test_report_without_valid_sources_is_refused():
    with pytest.raises(prompts.BadAnswer):
        prompts.read_report('{"summary": []}', {1})
    report = prompts.read_report(
        json.dumps(
            {
                "summary": [{"text": "a", "sources": [1, "2", 7]}],
                "divergences": [{"topic": "t", "positions": [{"text": "x", "source": 1}]}],
            }
        ),
        {1},
    )
    assert report["summary"][0]["sources"] == [1] and report["divergences"] == []
