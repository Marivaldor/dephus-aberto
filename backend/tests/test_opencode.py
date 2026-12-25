"""OpenCode Go por um servidor local, que confere o que a documentação pede. Nada sai daqui."""

import json
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pydantic_ai.messages import ModelRequest, SystemPromptPart, UserPromptPart
from pydantic_ai.tools import ToolDefinition

from apps.ai import catalog, clients
from apps.ai.gateway import Toolbox, stream_reply
from apps.ai.models import AISettings, ProviderCredential, UsageRecord
from apps.contexts.models import Context
from apps.core.crypto import encrypt
from apps.core.db import data_scope

MODELS = [key for key in catalog.models() if key.startswith("opencode:")]


@pytest.fixture
def opencode(monkeypatch):
    class Server(BaseHTTPRequestHandler):
        seen: list = []
        status = 200

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            Server.seen.append({"path": self.path, "headers": self.headers, "body": body})
            status = Server.status if "x-opencode-session" in self.headers else 400
            self.send_response(status)
            kind = "text/event-stream" if status == 200 else "application/json"
            self.send_header("Content-Type", kind)
            self.end_headers()
            if status != 200:
                return self.wfile.write(b'{"type":"error","error":{"type":"x","message":"x"}}')
            if body.get("tools") and len(Server.seen) == 1:
                call = {"name": "consultar_tarefas", "arguments": "{}"}
                call = {"index": 0, "id": "c1", "type": "function", "function": call}
                delta, finish = {"reasoning_content": "pensei", "tool_calls": [call]}, "tool_calls"
            else:
                delta, finish = {"content": "Pronto"}, "stop"
            chunk = {
                "id": "x",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": body["model"],
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100},
            }
            self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode())

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    path = clients.OPENCODE_URL.removeprefix("https://opencode.ai")
    monkeypatch.setattr(clients, "OPENCODE_URL", f"http://127.0.0.1:{server.server_port}{path}")
    yield Server
    server.shutdown()


def reply(owner, primary, fallback="", tools=True, conversation="conversa-1"):
    with data_scope(owner.pk):
        choice = {"primary_model": primary, "fallback_model": fallback}
        AISettings.objects.update_or_create(owner=owner, defaults=choice)
        ProviderCredential.objects.update_or_create(
            owner=owner, provider="opencode", defaults={"api_key": encrypt("chave-ficticia")}
        )
        context = Context.objects.get(slug="pessoal").pk
        Context.objects.filter(pk=context).update(external_ai_allowed=True)
    tool = ToolDefinition(name="consultar_tarefas", description="Lista")
    return stream_reply(
        owner_id=owner.pk,
        context_id=context,
        agent="assistente",
        task="chat",
        messages=[ModelRequest(parts=[SystemPromptPart("Regras"), UserPromptPart("Oi")])],
        prompt_size=10,
        on_text=lambda text: None,
        on_reset=lambda: None,
        keep_going=lambda: True,
        conversation=conversation,
        toolbox=Toolbox([tool], lambda name, args: "Nenhuma tarefa") if tools else None,
    )


@pytest.mark.parametrize("model", MODELS)
def test_tools_work_and_the_request_follows_the_documentation(owner, opencode, model):
    assert reply(owner, model).text == "Pronto"
    first, second = opencode.seen
    assert first["path"] == "/inference/go/openai/v1/chat/completions"
    for sent in (first, second):
        assert sent["headers"]["Authorization"] == "Bearer chave-ficticia"
        assert sent["headers"]["User-Agent"] == "dephus/1.0"
        assert sent["body"]["model"] == model.partition(":")[2]
    sessions = {sent["headers"]["x-opencode-session"] for sent in opencode.seen}
    assert len(sessions) == 1 and "conversa-1" not in sessions.pop()
    asked, answered = second["body"]["messages"][-2:]
    assert asked["tool_calls"][0]["id"] == answered["tool_call_id"] == "c1"
    if "deepseek" in model:  # sem raciocínio, que a DeepSeek exigiria de toda a conversa
        assert second["body"]["thinking"] == {"type": "disabled"}
    else:
        assert "thinking" not in second["body"] and asked["reasoning_content"] == "pensei"


def test_the_session_follows_the_conversation(owner, opencode):
    for conversation in ("a", "a", "b", None, None):
        reply(owner, MODELS[0], tools=False, conversation=conversation)
    found = [sent["headers"]["x-opencode-session"] for sent in opencode.seen]
    assert found[0] == found[1] and len(set(found)) == 4


@pytest.mark.parametrize(("status", "expected"), [(403, "assinatura Go"), (429, "franquia do Go")])
def test_refusals_are_explained_and_the_reserve_answers(
    owner, opencode, settings, monkeypatch, status, expected
):
    from apps.ai.errors import AIError

    settings.AI_SIMULATED = True
    opencode.status = status
    with pytest.raises(AIError) as failure:
        reply(owner, MODELS[0])
    assert expected in failure.value.message
    found = reply(owner, MODELS[0], "simulado:fluente")
    assert found.model == "simulado:fluente"
    assert found.failures == [{"modelo": MODELS[0], "motivo": f"http_{status}"}]


def test_usage_counts_at_list_price(owner, opencode):
    reply(owner, "opencode:glm-5.3", tools=False)
    with data_scope(owner.pk):
        # 1.000 de entrada a 1,40 e 100 de saída a 4,40, por milhão
        assert UsageRecord.objects.get().cost_usd == Decimal("0.001840")
