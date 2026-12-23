"""Plano do ChatGPT como reserva, contra um servidor local que segue o contrato documentado."""

import importlib.util
import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.utils import timezone

from apps.ai import chatgpt, clients, costs
from apps.ai.models import AISettings, ChatGPTConnection, ProviderCredential, UsageRecord
from apps.audit.models import AuditEvent
from apps.chat import tasks
from apps.contexts.models import Context
from apps.core.crypto import decrypt, encrypt
from apps.core.db import activate_scope, data_scope
from apps.heartbeat.collectors import ai_balance

PLAN, DEEPSEEK = "chatgpt:plano", "deepseek:deepseek-flash"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
URL = "/api/v1/ai/chatgpt"


class OpenAI:
    """Respostas da OpenAI e da DeepSeek, com o que cada teste quiser mudar."""

    def __init__(self):
        self.requests = []
        self.refresh_error = ""
        self.stream_error = ""
        self.models_status = 200
        self.tokens = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def reply(self, body, status=200, kind="application/json"):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.end_headers()
                self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

            def do_GET(self):
                outer.requests.append(
                    (self.path, {k.lower(): v for k, v in self.headers.items()}, None)
                )
                if self.path == "/discovery":
                    self.reply(
                        {
                            "jwks_uri": f"{outer.url}/jwks",
                            "revocation_endpoint": f"{outer.url}/revoke",
                        }
                    )
                elif self.path == "/jwks":
                    key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
                    self.reply({"keys": [{**key, "kid": "k1", "use": "sig", "alg": "RS256"}]})
                else:
                    hidden = {"slug": "oculto", "display_name": "Oculto", "visibility": "hide"}
                    shown = {"slug": "gpt-x", "display_name": "GPT X", "visibility": "list"}
                    self.reply({"models": [hidden, shown]}, outer.models_status)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
                is_json = "json" in self.headers.get("Content-Type", "")
                body = json.loads(raw) if is_json else dict(urllib.parse.parse_qsl(raw))
                outer.requests.append(
                    (self.path, {k.lower(): v for k, v in self.headers.items()}, body)
                )
                if self.path == "/token":
                    if outer.refresh_error:
                        self.reply({"error": outer.refresh_error}, 400)
                    else:
                        self.reply(outer.tokens)
                elif self.path == "/revoke":
                    self.reply(b"")
                elif self.path.endswith("/chat/completions"):
                    self.reply({"error": {"message": "Insufficient Balance"}}, 402)
                else:
                    self.reply(outer.events(), kind="text/event-stream")

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def events(self) -> bytes:
        base = {"id": "r1", "object": "response", "created_at": 1, "model": "gpt-x", "output": []}
        base |= {"parallel_tool_calls": True, "tool_choice": "auto", "tools": []}
        item = {"id": "m1", "type": "message", "role": "assistant", "content": []}
        text = {"item_id": "m1", "output_index": 0, "content_index": 0}
        events = [
            {"type": "response.created", "response": {**base, "status": "in_progress"}},
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {**item, "status": "in_progress"},
            },
            {
                "type": "response.output_text.delta",
                **text,
                "delta": "Oi pelo plano",
                "logprobs": [],
            },
        ]
        if self.stream_error:
            error = {"code": self.stream_error, "message": "x"}
            events.append(
                {
                    "type": "response.failed",
                    "response": {**base, "status": "failed", "error": error},
                }
            )
        else:
            usage = {
                "input_tokens": 50,
                "output_tokens": 5,
                "total_tokens": 55,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens_details": {"reasoning_tokens": 0},
            }
            events.append(
                {
                    "type": "response.completed",
                    "response": {**base, "status": "completed", "usage": usage},
                }
            )
        return "".join(
            f"event: {e['type']}\ndata: {json.dumps({**e, 'sequence_number': n})}\n\n"
            for n, e in enumerate(events)
        ).encode()

    def calls(self, path):
        return [r for r in self.requests if r[0] == path]


@pytest.fixture
def openai(monkeypatch, settings):
    settings.CHATGPT_PLAN = settings.AI_SIMULATED = True
    server = OpenAI()
    monkeypatch.setattr(chatgpt, "DISCOVERY_URL", f"{server.url}/discovery")
    monkeypatch.setattr(chatgpt, "TOKEN_URL", f"{server.url}/token")
    monkeypatch.setattr(chatgpt, "API_URL", f"{server.url}/v1")
    yield server
    server.server.shutdown()


@pytest.fixture
def queue(monkeypatch):
    jobs = []
    monkeypatch.setattr(tasks.generate_reply, "delay", lambda *args: jobs.append(args))
    monkeypatch.setattr(tasks.suggest_memories, "delay", lambda *args: None)
    return jobs


def id_token(key=KEY, **changes):
    now = int(time.time())
    claims = {"iss": chatgpt.ISSUER, "aud": "oaiapp_1", "sub": "conta-1", "nonce": "n" * 20}
    claims |= {"email": "dono@example.com", "iat": now, "exp": now + 3600, **changes}
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


def login_file(host_id, **changes):
    return {
        "host_id": host_id,
        "client_id": "oaiapp_1",
        "nonce": "n" * 20,
        "scope": f"openid offline_access {chatgpt.PLAN_SCOPE}",
        "access_token": "acesso-1",
        "refresh_token": "renovacao-1",
        "id_token": id_token(),
        "expires_in": 3600,
        **changes,
    }


def connect(browser):
    host_id = browser.get(URL).json()["host_id"]
    browser.confirm_code()
    return browser.send("post", URL, login_file(host_id))


def configure(user, primary=DEEPSEEK, fallback=PLAN, limit="20"):
    with data_scope(user.pk):
        AISettings.objects.create(
            owner=user,
            primary_model=primary,
            fallback_model=fallback,
            monthly_limit_usd=Decimal(limit),
        )
        ProviderCredential.objects.create(owner=user, provider="deepseek", api_key=encrypt("k"))
        Context.objects.filter(slug="pessoal").update(external_ai_allowed=True)


def ask(browser, queue, context="pessoal"):
    path = f"/api/v1/contexts/{context}/conversations"
    conversation = browser.send("post", path, {"content": "Olá"}).json()["id"]
    tasks.generate_reply(*queue.pop())
    return browser.get(f"/api/v1/conversations/{conversation}").json()["messages"][-1]


@pytest.fixture
def deepseek_empty(openai, monkeypatch):
    """A DeepSeek responde 402, o código documentado para saldo insuficiente."""
    monkeypatch.setenv("DEEPSEEK_BASE_URL", f"{openai.url}/deepseek")
    original = clients.DeepSeekProvider

    def provider(api_key):
        from openai import AsyncOpenAI

        client = AsyncOpenAI(base_url=f"{openai.url}/deepseek", api_key=api_key, max_retries=0)
        return original(openai_client=client)

    monkeypatch.setattr(clients, "DeepSeekProvider", provider)


def test_off_by_default(signed_in):
    assert signed_in.get(URL).status_code == 404
    assert PLAN not in [m["key"] for m in signed_in.get("/api/v1/ai").json()["models"]]


def test_connect_stores_encrypted_and_never_returns_tokens(signed_in, owner, openai):
    response = connect(signed_in)
    assert response.status_code == 200, response.content
    body = response.json()
    assert (body["connected"], body["model"]) == (True, "gpt-x")
    assert [m["slug"] for m in body["models"]] == ["gpt-x"]
    assert "acesso-1" not in response.content.decode()
    activate_scope(owner.pk)
    saved = ChatGPTConnection.objects.get()
    assert "renovacao-1" not in saved.refresh_token
    assert decrypt(saved.refresh_token) == "renovacao-1"
    event = AuditEvent.objects.get(action="ia.chatgpt_conectado")
    assert "acesso" not in json.dumps(event.details)


@pytest.mark.parametrize(
    "change",
    [
        {"host_id": "urn:uuid:outro"},
        {"scope": "openid"},
        {"nonce": "outro"},
        {"client_id": "oaiapp_2"},
        {"id_token": id_token(exp=1)},
        {"id_token": id_token(iss="https://falso.example")},
        {"id_token": id_token(rsa.generate_private_key(public_exponent=65537, key_size=2048))},
    ],
)
def test_invalid_login_is_refused(signed_in, owner, openai, change):
    host_id = signed_in.get(URL).json()["host_id"]
    signed_in.confirm_code()
    response = signed_in.send("post", URL, {**login_file(host_id), **change})
    assert response.status_code == 400
    assert signed_in.get(URL).json()["connected"] is False


def test_connecting_needs_recent_second_factor(signed_in, openai, monkeypatch, settings):
    host_id = signed_in.get(URL).json()["host_id"]
    settings.ACCOUNT_REAUTHENTICATION_TIMEOUT = -1
    assert signed_in.send("post", URL, login_file(host_id)).status_code == 403


def test_plan_answers_when_the_balance_ends(signed_in, owner, openai, queue, deepseek_empty):
    configure(owner)
    connect(signed_in)
    reply = ask(signed_in, queue)
    assert (reply["status"], reply["model"], reply["content"]) == ("done", PLAN, "Oi pelo plano")
    _, headers, body = openai.calls("/v1/responses")[0]
    assert headers["authorization"] == "Bearer acesso-1"
    assert (body["model"], body["store"], body["stream"]) == ("gpt-x", False, True)
    assert "system" not in [m.get("role") for m in body["input"]]
    forbidden = {"max_output_tokens", "temperature", "top_p", "truncation", "user", "metadata"}
    assert not forbidden & set(body)
    activate_scope(owner.pk)
    assert AuditEvent.objects.get(action="ia.troca_de_modelo").details["falhas"] == [
        {"modelo": DEEPSEEK, "motivo": "http_402"}
    ]
    assert UsageRecord.objects.get(model=PLAN).cost_usd == 0
    [notice] = ai_balance(None, None, {})
    assert notice.title == "Saldo esgotado: DeepSeek"


def test_plan_answers_when_the_monthly_limit_ends(signed_in, owner, openai, queue):
    configure(owner, limit="0.001")
    connect(signed_in)
    assert ask(signed_in, queue)["model"] == PLAN
    assert not openai.calls("/deepseek/chat/completions")


def test_blocked_context_never_reaches_the_plan(signed_in, owner, openai, queue):
    configure(owner, primary=PLAN, fallback="")
    connect(signed_in)
    reply = ask(signed_in, queue, context="profissional")
    assert "bloqueada neste contexto" in reply["error"]
    assert not openai.calls("/v1/responses")


def test_plan_limit_is_explained_and_reported(signed_in, owner, openai, queue):
    configure(owner, primary=PLAN, fallback="")
    connect(signed_in)
    openai.stream_error = costs.PLAN_LIMIT
    reply = ask(signed_in, queue)
    assert (reply["status"], reply["error"]) == (
        "failed",
        "O limite do plano do ChatGPT foi atingido.",
    )
    activate_scope(owner.pk)
    [notice] = ai_balance(None, None, {})
    assert notice.title == "Limite atingido: Plano do ChatGPT"
    openai.stream_error = ""
    ask(signed_in, queue)
    activate_scope(owner.pk)
    assert list(ai_balance(None, None, {})) == []


def expire(owner):
    with data_scope(owner.pk):
        ChatGPTConnection.objects.update(expires_at=timezone.now() - timedelta(hours=1))


def test_refresh_rotates_the_token(signed_in, owner, openai, queue):
    configure(owner, primary=PLAN, fallback="")
    connect(signed_in)
    expire(owner)
    openai.tokens = {"access_token": "acesso-2", "refresh_token": "renovacao-2", "expires_in": 3600}
    ask(signed_in, queue)
    ask(signed_in, queue)
    [(_, _, form)] = openai.calls("/token")
    assert form["refresh_token"] == "renovacao-1"
    assert (form["client_id"], form["resource"]) == ("oaiapp_1", chatgpt.API_URL)
    assert openai.calls("/v1/responses")[0][1]["authorization"] == "Bearer acesso-2"
    activate_scope(owner.pk)
    assert decrypt(ChatGPTConnection.objects.get().refresh_token) == "renovacao-2"


@pytest.mark.parametrize(
    ("error", "connected"), [("invalid_grant", False), ("temporarily_unavailable", True)]
)
def test_only_terminal_errors_end_the_connection(signed_in, owner, openai, queue, error, connected):
    configure(owner, primary=PLAN, fallback="")
    connect(signed_in)
    expire(owner)
    openai.refresh_error = error
    assert ask(signed_in, queue)["status"] == "failed"
    state = signed_in.get(URL).json()
    assert state["connected"] is connected
    assert state["client_id"] == "oaiapp_1"  # o registro é reaproveitado no próximo login


def test_failed_model_list_keeps_a_renewed_token(signed_in, owner, openai):
    connect(signed_in)
    expire(owner)
    openai.tokens = {"access_token": "acesso-2", "refresh_token": "renovacao-2", "expires_in": 3600}
    openai.models_status = 503
    response = signed_in.send("patch", URL, {})
    assert response.status_code == 200 and response.json()["notice"]
    activate_scope(owner.pk)
    assert decrypt(ChatGPTConnection.objects.get().refresh_token) == "renovacao-2"


def test_disconnect_revokes_and_erases(signed_in, owner, openai):
    connect(signed_in)
    response = signed_in.send("delete", URL).json()
    assert (response["connected"], response["revoked"]) == (False, True)
    assert openai.calls("/revoke")[0][2]["token"] == "renovacao-1"
    activate_scope(owner.pk)
    saved = ChatGPTConnection.objects.get()
    assert (saved.access_token, saved.refresh_token) == ("", "")


def test_background_tasks_never_use_the_plan(signed_in, owner, openai):
    from apps.ai.errors import AIError
    from apps.ai.gateway import stream_reply

    configure(owner, primary=PLAN, fallback="")
    connect(signed_in)
    context = Context.objects.get(slug="pessoal")
    with pytest.raises(AIError) as failure:
        stream_reply(
            owner_id=owner.pk,
            context_id=context.pk,
            agent="memoria",
            task="sugestao",
            messages=[],
            prompt_size=1,
            on_text=print,
            on_reset=print,
            keep_going=lambda: True,
        )
    assert failure.value.code == "plan_only_chat"
    assert not openai.calls("/v1/responses")


def test_login_program_follows_the_documented_flow(openai, monkeypatch, tmp_path):
    path = Path(__file__).parents[2] / "web/public/conectar_chatgpt.py"
    spec = importlib.util.spec_from_file_location("conectar_chatgpt", path)
    program = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(program)
    monkeypatch.setattr(program, "TOKEN_URL", f"{openai.url}/token")
    openai.tokens = {"access_token": "a", "refresh_token": "r", "id_token": "i", "scope": "s"}
    sent = {}

    def browser(url):
        sent.update(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))

        def come_back():
            for state in ("falso", sent["state"]):
                query = urllib.parse.urlencode(
                    {"code": "c1", "state": state, "client_id": "oaiapp_9"}
                )
                try:
                    urllib.request.urlopen(f"{sent['redirect_uri']}?{query}").read()  # noqa: S310
                except urllib.error.HTTPError as exc:
                    assert exc.code == 404

        threading.Thread(target=come_back).start()

    monkeypatch.setattr(program.webbrowser, "open", browser)
    out = tmp_path / "saida.json"
    assert program.main(["--host-id", "urn:uuid:1", "--port", "0", "--saida", str(out)]) == 0
    assert sent["client_id"] == "dynamic_agent_client"
    assert sent["code_challenge_method"] == "S256"
    [(_, _, form)] = openai.calls("/token")
    assert (form["client_id"], form["code"]) == ("oaiapp_9", "c1")
    assert form["redirect_uri"] == sent["redirect_uri"]
    saved = json.loads(out.read_text())
    assert (saved["client_id"], saved["nonce"]) == ("oaiapp_9", sent["nonce"])
    assert out.stat().st_mode & 0o777 == 0o600
