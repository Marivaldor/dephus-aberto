import json
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from apps.ai import clients, costs
from apps.ai.models import AISettings, Budget, ProviderCredential, UsageRecord
from apps.audit.models import AuditEvent
from apps.chat import stream, tasks
from apps.chat.models import Conversation, Message, Status
from apps.contexts.models import Context
from apps.core.crypto import encrypt
from apps.core.db import activate_scope, data_scope

FLUENT, BROKEN = "simulado:fluente", "simulado:indisponivel"


@pytest.fixture(autouse=True)
def queue(monkeypatch, settings):
    settings.AI_SIMULATED = True
    jobs = []
    monkeypatch.setattr(tasks.generate_reply, "delay", lambda *args: jobs.append(args))
    return jobs


def configure(user, primary=FLUENT, fallback="", limit="20"):
    with data_scope(user.pk):
        AISettings.objects.update_or_create(
            owner=user,
            defaults={
                "primary_model": primary,
                "fallback_model": fallback,
                "monthly_limit_usd": Decimal(limit),
            },
        )


def start(browser, text="Olá", context="pessoal"):
    response = browser.send("post", f"/api/v1/contexts/{context}/conversations", {"content": text})
    assert response.status_code == 201, response.content
    return response.json()["id"]


def run(queue):
    tasks.generate_reply(*queue.pop())


def last_reply(browser, conversation):
    return browser.get(f"/api/v1/conversations/{conversation}").json()["messages"][-1]


def test_reply_is_generated_stored_and_charged(signed_in, owner, queue):
    configure(owner)
    conversation = start(signed_in)
    assert last_reply(signed_in, conversation)["status"] == "queued"
    run(queue)
    reply = last_reply(signed_in, conversation)
    assert reply["status"] == "done"
    assert "Você escreveu: Olá" in reply["content"]
    activate_scope(owner.pk)
    usage = UsageRecord.objects.get()
    assert (usage.agent, usage.task, usage.status) == ("assistente", "chat", "informado")
    assert 0 < usage.cost_usd < Decimal("0.001")


def test_events_replay_and_resume(signed_in, owner, queue):
    configure(owner)
    conversation = start(signed_in)
    run(queue)
    reply = last_reply(signed_in, conversation)
    url = f"/api/v1/messages/{reply['id']}/events"
    full = b"".join(signed_in.get(url).streaming_content).decode()
    blocks = [b for b in full.split("\n\n") if b.startswith("id:")]
    text = "".join(json.loads(b.split("data: ")[1]) for b in blocks if "event: delta" in b)
    assert text == reply["content"]
    middle = blocks[2].split("\n")[0].removeprefix("id: ")
    resumed = signed_in.client.get(url, headers={"Last-Event-ID": middle})
    rest = b"".join(resumed.streaming_content).decode()
    assert blocks[2] not in rest
    assert blocks[3] in rest and "event: done" in rest


def test_fallback_answers_and_switch_is_audited(signed_in, owner, queue):
    configure(owner, primary=BROKEN, fallback=FLUENT)
    conversation = start(signed_in)
    run(queue)
    reply = last_reply(signed_in, conversation)
    assert (reply["status"], reply["model"]) == ("done", FLUENT)
    activate_scope(owner.pk)
    event = AuditEvent.objects.get(action="ia.troca_de_modelo")
    assert event.details["falhas"] == [{"modelo": BROKEN, "motivo": "http_503"}]
    assert costs.spent(model=BROKEN) == 0


def test_all_models_down_fails_with_explanation(signed_in, owner, queue):
    configure(owner, primary=BROKEN)
    conversation = start(signed_in)
    run(queue)
    reply = last_reply(signed_in, conversation)
    assert reply["status"] == "failed"
    assert "não respondeu" in reply["error"]


def test_total_budget_blocks_before_calling(signed_in, owner, queue, monkeypatch):
    configure(owner, limit="0.01")  # a reserva máxima de uma resposta passa disso
    monkeypatch.setattr(clients, "build", lambda *a: pytest.fail("chamou o provedor"))
    conversation = start(signed_in)
    run(queue)
    assert "teto mensal" in last_reply(signed_in, conversation)["error"]


@pytest.mark.parametrize(("task", "blocked"), [("", True), ("chat", True), ("resumo", False)])
def test_budget_by_agent_and_task(signed_in, owner, queue, task, blocked):
    configure(owner)
    with data_scope(owner.pk):
        Budget.objects.create(owner=owner, agent="assistente", task=task, monthly_limit_usd=0)
    conversation = start(signed_in)
    run(queue)
    assert (last_reply(signed_in, conversation)["status"] == "failed") is blocked


def test_blocked_context_never_reaches_an_external_provider(signed_in, owner, queue, monkeypatch):
    configure(owner, primary="deepseek:deepseek-flash", fallback=FLUENT)
    with data_scope(owner.pk):
        ProviderCredential.objects.create(owner=owner, provider="deepseek", api_key=encrypt("k"))
    monkeypatch.setattr(clients, "build", lambda *a: pytest.fail("chamou o provedor"))
    conversation = start(signed_in, context="profissional")
    run(queue)
    assert "bloqueada neste contexto" in last_reply(signed_in, conversation)["error"]
    activate_scope(owner.pk)
    assert not UsageRecord.objects.exists()


def test_stop_keeps_the_partial_text(signed_in, owner, queue):
    configure(owner)
    conversation = start(signed_in, "resposta longa")
    reply = last_reply(signed_in, conversation)
    threading.Timer(0.6, stream.request_stop, [reply["id"]]).start()
    run(queue)
    reply = last_reply(signed_in, conversation)
    assert reply["status"] == "stopped"
    assert 0 < len(reply["content"]) < 2000
    activate_scope(owner.pk)
    assert UsageRecord.objects.get().status == "estimado"


def test_one_reply_at_a_time_and_no_double_execution(signed_in, owner, queue):
    configure(owner)
    conversation = start(signed_in)
    url = f"/api/v1/conversations/{conversation}/messages"
    assert signed_in.send("post", url, {"content": "de novo"}).status_code == 409
    job = queue[-1]
    run(queue)
    tasks.generate_reply(*job)
    activate_scope(owner.pk)
    assert UsageRecord.objects.count() == 1
    assert signed_in.send("post", url, {"content": "agora sim"}).status_code == 201


def test_history_goes_to_the_model_and_lost_reply_is_released(signed_in, owner, queue, monkeypatch):
    configure(owner)
    conversation = start(signed_in)
    run(queue)
    url = f"/api/v1/conversations/{conversation}/messages"
    signed_in.send("post", url, {"content": "segunda"})
    run(queue)
    assert "Resposta simulada 2" in last_reply(signed_in, conversation)["content"]
    signed_in.send("post", url, {"content": "terceira"})
    monkeypatch.setattr("apps.chat.services.LOST_AFTER", costs.timezone.timedelta(0))
    assert last_reply(signed_in, conversation)["status"] == "failed"


def test_conversations_do_not_cross_contexts_or_users(signed_in, owner, other_user, queue):
    configure(owner)
    conversation = start(signed_in, context="profissional")
    assert signed_in.get("/api/v1/contexts/empresa/conversations").json() == []
    with data_scope(owner.pk):
        empresa = Context.objects.get(slug="empresa").pk
    with data_scope(owner.pk, empresa):
        assert not Conversation.objects.exists() and not Message.objects.exists()
    with data_scope(other_user.pk):
        assert not Message.objects.exists()
    assert signed_in.send("delete", f"/api/v1/conversations/{conversation}").status_code == 204
    activate_scope(owner.pk)
    assert not Message.objects.exists()


def test_key_is_encrypted_never_returned_and_needs_recent_code(signed_in, owner):
    url = "/api/v1/ai/providers/deepseek"
    assert signed_in.send("put", url, {"api_key": "sk-segredo-123"}).status_code == 403
    signed_in.confirm_code()
    assert signed_in.send("put", url, {"api_key": "sk-segredo-123"}).status_code == 204
    body = signed_in.get("/api/v1/ai").content.decode()
    assert "sk-segredo" not in body
    activate_scope(owner.pk)
    assert "sk-segredo" not in ProviderCredential.objects.get().api_key
    assert "sk-segredo" not in str(list(AuditEvent.objects.values_list("details", "target")))


def test_settings_change_and_unknown_model(signed_in):
    signed_in.confirm_code()
    bad = signed_in.send("patch", "/api/v1/ai", {"primary_model": "x:y"})
    assert bad.status_code == 400
    good = signed_in.send(
        "patch", "/api/v1/ai", {"primary_model": FLUENT, "monthly_limit_usd": "15"}
    )
    assert good.json()["primary_model"] == FLUENT
    budget = {"agent": "assistente", "task": "chat", "monthly_limit_usd": "5"}
    for _ in range(2):
        assert signed_in.send("put", "/api/v1/ai/budgets", budget).status_code == 204
    overview = signed_in.get("/api/v1/ai").json()
    assert overview["settings"]["monthly_limit_usd"] == "15.00"
    assert len(overview["budgets"]) == 1


class FakeProvider(BaseHTTPRequestHandler):
    """Fala o protocolo de streaming compatível com OpenAI, como DeepSeek e OpenCode Go."""

    seen: dict = {}

    def do_POST(self):
        size = int(self.headers["Content-Length"])
        FakeProvider.seen = {
            "path": self.path,
            "auth": self.headers["Authorization"],
            "agent": self.headers["User-Agent"],
            "session": self.headers["x-opencode-session"],
            "body": json.loads(self.rfile.read(size)),
        }
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        base = {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": "m"}
        for delta, finish in [
            ({"role": "assistant", "content": "Oi, "}, None),
            ({"content": "tudo bem?"}, None),
            ({}, "stop"),
        ]:
            choice = {"index": 0, "delta": delta, "finish_reason": finish}
            self.wfile.write(f"data: {json.dumps({**base, 'choices': [choice]})}\n\n".encode())
        usage = {
            "prompt_tokens": 1000,
            "completion_tokens": 100,
            "total_tokens": 1100,
            "prompt_tokens_details": {"cached_tokens": 400},
        }
        final = {**base, "choices": [], "usage": usage}
        self.wfile.write(f"data: {json.dumps(final)}\n\ndata: [DONE]\n\n".encode())

    def log_message(self, *args):
        pass


def test_real_protocol_with_authorization_and_reported_cost(signed_in, owner, queue, monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), FakeProvider)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(clients, "OPENCODE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    configure(owner, primary="opencode:deepseek-v4.1-flash")
    with data_scope(owner.pk):
        ProviderCredential.objects.create(
            owner=owner, provider="opencode", api_key=encrypt("chave-de-teste")
        )
        Context.objects.filter(slug="empresa").update(external_ai_allowed=True)
    conversation = start(signed_in, "bom dia", context="empresa")
    run(queue)
    first = FakeProvider.seen["session"]
    url = f"/api/v1/conversations/{conversation}/messages"
    assert signed_in.send("post", url, {"content": "e agora?"}).status_code == 201
    run(queue)
    same = FakeProvider.seen["session"]
    other = start(signed_in, "outro assunto", context="empresa")
    run(queue)
    server.shutdown()
    # A sessão é a mesma na conversa inteira, muda em outra e não revela o identificador.
    assert first == same != FakeProvider.seen["session"]
    assert first.startswith("ses_") and str(conversation) not in first and other != conversation
    reply = last_reply(signed_in, conversation)
    assert (reply["status"], reply["content"]) == (Status.DONE, "Oi, tudo bem?")
    seen = FakeProvider.seen
    assert seen["path"] == "/v1/chat/completions"
    assert seen["auth"] == "Bearer chave-de-teste"
    assert seen["body"]["stream"] is True
    assert [m["role"] for m in seen["body"]["messages"]] == ["system", "user"]
    activate_scope(owner.pk)
    # 600 novos a 0,30 + 400 em cache a 0,006 + 100 de saída a 1,20, por milhão
    assert UsageRecord.objects.first().cost_usd == Decimal("0.000302")
