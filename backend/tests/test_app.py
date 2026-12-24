"""O que o aplicativo usa: entrada por código de sessão e envios que podem se repetir."""

import uuid

import pytest
from allauth.mfa.totp.internal import auth as totp
from django.core.cache import cache
from django.db import transaction
from django.test import Client

from apps.audit.models import AuditEvent
from apps.core.db import activate_scope
from apps.todo.models import Task
from tests.conftest import PASSWORD

AUTH = "/_allauth/app/v1"
TASKS = "/api/v1/contexts/pessoal/tasks"


class Phone:
    """Sem cookie: só o cabeçalho com o código da sessão."""

    def __init__(self, secret):
        self.client = Client(enforce_csrf_checks=True, HTTP_USER_AGENT="Dephus Android")
        self.secret, self.token = secret, ""

    def send(self, method, path, body=None):
        self.client.cookies.clear()
        headers = {"X-Session-Token": self.token} if self.token else {}
        send = getattr(self.client, method)
        answer = send(path, body or {}, content_type="application/json", headers=headers)
        if answer.headers.get("Content-Type", "").startswith("application/json"):
            self.token = answer.json().get("meta", {}).get("session_token") or self.token
        return answer

    def code(self):
        counter = next(iter(totp.yield_hotp_counters_from_time()))
        return totp.format_hotp_value(totp.hotp_value(self.secret, counter))

    def login(self):
        body = {"email": "dono@example.com", "password": PASSWORD}
        assert self.send("post", f"{AUTH}/auth/login", body).status_code == 401
        cache.clear()  # o código acabou de ser usado na web
        return self.send("post", f"{AUTH}/auth/2fa/authenticate", {"code": self.code()})


@pytest.fixture
def phone(signed_in):
    phone = Phone(signed_in.secret)
    assert phone.login().status_code == 200
    return phone


def test_password_alone_opens_nothing(signed_in):
    phone = Phone(signed_in.secret)
    body = {"email": "dono@example.com", "password": PASSWORD}
    assert phone.send("post", f"{AUTH}/auth/login", body).status_code == 401
    assert phone.token  # existe, mas ainda falta o segundo fator
    assert phone.send("get", "/api/v1/me").status_code == 401
    phone.token = "inventado"
    assert phone.send("get", "/api/v1/me").status_code == 401


def test_phone_uses_the_same_rules_as_the_web(phone, owner):
    assert phone.send("get", "/api/v1/me").json()["email"] == "dono@example.com"
    assert phone.send("post", TASKS, {"title": "Do celular"}).status_code == 201
    # Alteração sensível pede o código de novo, e a confirmação vale para esta sessão.
    assert phone.send("post", "/api/v1/stop").status_code == 204
    with transaction.atomic():  # a recusa desfaz a transação da requisição, não a do teste
        refused = phone.send("delete", "/api/v1/stop")
    assert refused.status_code == 403 and refused.json()["code"] == "reauthentication_required"
    cache.clear()
    confirm = f"{AUTH}/auth/2fa/reauthenticate"
    assert phone.send("post", confirm, {"code": phone.code()}).status_code == 200
    assert phone.send("delete", "/api/v1/stop").status_code == 204
    activate_scope(owner.pk)
    assert AuditEvent.objects.filter(action="parada_geral.encerrada").exists()


def test_phone_session_can_be_ended_from_the_web(phone, signed_in):
    sessions = f"{AUTH.replace('app', 'browser')}/auth/sessions"
    rows = signed_in.get(sessions).json()["data"]
    row = next(r for r in rows if r["user_agent"] == "Dephus Android")
    assert not row["is_current"]
    assert signed_in.send("delete", sessions, {"sessions": [row["id"]]}).status_code == 200
    assert phone.send("get", "/api/v1/me").status_code == 401


def test_logout_ends_the_token(phone):
    assert phone.send("delete", f"{AUTH}/auth/session").status_code == 401
    assert phone.send("get", "/api/v1/me").status_code == 401


def test_repeated_task_is_created_once(phone, owner):
    body = {"title": "Sem rede", "client_id": str(uuid.uuid4())}
    first, second = (phone.send("post", TASKS, body) for _ in range(2))
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    elsewhere = phone.send("post", TASKS.replace("pessoal", "desenvolvimento"), body)
    assert elsewhere.status_code == 409
    activate_scope(owner.pk)
    assert Task.objects.count() == 1


def test_late_change_does_not_erase_a_newer_one(phone):
    task = phone.send("post", TASKS, {"title": "Original"}).json()
    path = f"/api/v1/tasks/{task['id']}"
    newer = phone.send("patch", path, {"title": "Nova", "seen": task["updated_at"]}).json()
    late = phone.send("patch", path, {"done": True, "seen": task["updated_at"]})
    assert late.status_code == 409 and late.json()["code"] == "task_changed"
    done = phone.send("patch", path, {"done": True, "seen": newer["updated_at"]}).json()
    assert done["title"] == "Nova" and done["done_at"]
