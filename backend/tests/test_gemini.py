"""Gemini contra um servidor local que segue o contrato de `streamGenerateContent`.

Contrato: https://generativelanguage.googleapis.com/$discovery/rest?version=v1beta"""

import json
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from apps.ai import catalog, clients, costs
from apps.ai.models import AISettings, ProviderCredential, UsageRecord
from apps.chat import tasks
from apps.contexts.models import Context
from apps.core.crypto import encrypt
from apps.core.db import activate_scope, data_scope
from tests.test_chat import last_reply, start

HELIUM, LITE = "gemini:gemini-helium", "gemini:gemini-3.5-flash-lite"


class Google:
    def __init__(self):
        self.requests, self.answers, self.failure = [], [], None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                headers = {k.lower(): v for k, v in self.headers.items()}
                outer.requests.append((self.path, headers, body))
                status, text = 200, ""
                if outer.failure:
                    status, text = outer.failure[0], json.dumps({"error": outer.failure[1]})
                else:
                    text = "".join(f"data: {json.dumps(e)}\r\n\r\n" for e in outer.answers.pop(0))
                self.send_response(status)
                kind = "application/json" if outer.failure else "text/event-stream"
                self.send_header("Content-Type", kind)
                self.end_headers()
                self.wfile.write(text.encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


def chunk(*parts, finish=None, **usage):
    candidate = {"content": {"role": "model", "parts": list(parts)}, "index": 0}
    if finish:
        candidate["finishReason"] = finish
    return {"candidates": [candidate], "usageMetadata": usage, "modelVersion": "gemini-helium"}


@pytest.fixture
def google(monkeypatch, settings, owner):
    server = Google()
    monkeypatch.setattr(clients, "GEMINI_URL", server.url)
    settings.AI_SIMULATED = True
    server.jobs = []
    monkeypatch.setattr(tasks.generate_reply, "delay", lambda *args: server.jobs.append(args))
    choose(owner, HELIUM)
    with data_scope(owner.pk):
        ProviderCredential.objects.create(owner=owner, provider="gemini", api_key=encrypt("g-1"))
        Context.objects.filter(slug="pessoal").update(external_ai_allowed=True, chat_tools=True)
    yield server
    server.server.shutdown()


def choose(owner, primary, fallback=""):
    with data_scope(owner.pk):
        AISettings.objects.update_or_create(
            owner=owner,
            defaults={
                "primary_model": primary,
                "fallback_model": fallback,
                "monthly_limit_usd": Decimal(20),
            },
        )


def ask(browser, google, text="Olá", context="pessoal"):
    conversation = start(browser, text, context)
    tasks.generate_reply(*google.jobs.pop())
    return last_reply(browser, conversation)


def test_reply_cost_and_privacy(signed_in, owner, google):
    google.answers = [
        [
            chunk({"text": "Bom "}),
            chunk(
                {"text": "dia"},
                finish="STOP",
                promptTokenCount=5000,
                cachedContentTokenCount=1000,
                candidatesTokenCount=100,
                thoughtsTokenCount=300,
                totalTokenCount=5400,
            ),
        ]
    ]
    reply = ask(signed_in, google)
    assert (reply["status"], reply["content"], reply["model"]) == ("done", "Bom dia", HELIUM)
    [(path, headers, body)] = google.requests
    assert path == "/v1beta/models/gemini-helium:streamGenerateContent?alt=sse"
    assert headers["x-goog-api-key"] == "g-1" and "g-1" not in path
    # Nada fica nos registros do projeto, e não há gravação paga no cache.
    assert body["store"] is False and body["cacheControl"] == {"mode": "OFF"}
    assert body["generationConfig"]["thinkingConfig"] == {"thinking_level": "LOW"}
    assert body["generationConfig"]["maxOutputTokens"] == 8192
    # O prazo do servidor vale para a resposta inteira, não para o intervalo entre trechos.
    assert int(headers["x-server-timeout"]) >= 600
    assert body["systemInstruction"]["parts"] and body["contents"][-1]["parts"][0]["text"] == "Olá"
    activate_scope(owner.pk)
    used = UsageRecord.objects.get()
    # O raciocínio é cobrado como saída.
    assert (used.input_tokens, used.cached_tokens, used.output_tokens) == (5000, 1000, 400)
    assert used.cost_usd == Decimal("0.009075")


def test_tools_return_the_signature(signed_in, owner, google):
    call = {"functionCall": {"name": "consultar_tarefas", "args": {}, "id": "c1"}}
    google.answers = [
        [chunk({**call, "thoughtSignature": "YXNzaW5hdHVyYQ=="}, finish="STOP")],
        [chunk({"text": "Nenhuma tarefa."}, finish="STOP", candidatesTokenCount=3)],
    ]
    reply = ask(signed_in, google, "Tenho tarefas?")
    assert reply["content"] == "Nenhuma tarefa."
    assert [tool["tool"] for tool in reply["tools"]] == ["consultar_tarefas"]
    first, second = (body for _, _, body in google.requests)
    names = [f["name"] for t in first["tools"] for f in t["functionDeclarations"]]
    assert "consultar_tarefas" in names
    said, answered = second["contents"][-2:]
    assert said["parts"][0]["thoughtSignature"] == "YXNzaW5hdHVyYQ=="
    assert answered["parts"][0]["functionResponse"]["name"] == "consultar_tarefas"


def test_lite_keeps_its_own_defaults(signed_in, owner, google):
    choose(owner, LITE)
    google.answers = [[chunk({"text": "Oi"}, finish="STOP", candidatesTokenCount=1)]]
    assert ask(signed_in, google)["model"] == LITE
    body = google.requests[0][2]
    assert body["store"] is False and "cacheControl" not in body
    assert "thinking_level" not in body["generationConfig"].get("thinkingConfig", {})


INVALID = {"code": 400, "status": "INVALID_ARGUMENT", "message": "API key not valid."}
INVALID["details"] = [{"reason": "API_KEY_INVALID", "domain": "googleapis.com"}]


@pytest.mark.parametrize(
    ("status", "error", "text"),
    [
        (400, INVALID, "recusou a chave"),
        (402, {"code": 402, "message": "Payment Required"}, "sem saldo"),
        (429, {"code": 429, "status": "RESOURCE_EXHAUSTED"}, "limitou as chamadas"),
        (503, {"code": 503, "status": "UNAVAILABLE"}, "não respondeu"),
    ],
)
def test_failures_are_explained_and_the_reserve_answers(
    signed_in, owner, google, status, error, text
):
    google.failure = (status, error)
    reply = ask(signed_in, google)
    assert reply["status"] == "failed" and text in reply["error"]
    assert len(google.requests) == 1  # sem repetição escondida
    activate_scope(owner.pk)
    assert costs.exhausted() == ({"gemini": costs.NO_BALANCE} if status == 402 else {})
    choose(owner, HELIUM, "simulado:fluente")
    reply = ask(signed_in, google)
    assert reply["status"] == "done" and reply["model"] == "simulado:fluente"


def test_blocked_answer_and_blocked_context(signed_in, owner, google):
    google.answers = [[chunk({"text": ""}, finish="SAFETY")]]
    assert "recusou responder" in ask(signed_in, google)["error"]
    google.requests.clear()
    assert "bloqueada" in ask(signed_in, google, context="desenvolvimento")["error"]
    assert google.requests == []


def test_key_screen_warns_about_the_free_level(signed_in):
    [row] = [p for p in signed_in.get("/api/v1/ai").json()["providers"] if p["slug"] == "gemini"]
    assert "faturamento" in row["note"]
    assert {m.name for m in catalog.models().values() if m.provider == "gemini"} == {
        "gemini-helium",
        "gemini-3.5-flash-lite",
        "gemini-4-neon",
    }
