import time

import pytest
from allauth.mfa.totp.internal import auth as totp
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection, transaction
from django.test import Client

from apps.contexts.services import create_default_contexts

PASSWORD = "uma-senha-longa-de-teste-42"
API = "/_allauth/browser/v1"


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()


@pytest.fixture(autouse=True)
def _run_on_commit(monkeypatch):
    """Cada teste vive em uma transação que nunca é confirmada. Em produção, on_commit roda
    ao fim da view, antes de a sessão ser salva; aqui, executamos na hora."""
    monkeypatch.setattr(transaction, "on_commit", lambda func, *args, **kwargs: func())


@pytest.fixture
def db_as_app(db):
    """O banco de teste é criado pelo dono das tabelas; os testes rodam como a aplicação."""
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL ROLE dephus_app")


@pytest.fixture
def owner(db_as_app):
    user = get_user_model().objects.create_user("dono@example.com", PASSWORD, first_name="Dono")
    create_default_contexts(user)
    return user


@pytest.fixture
def other_user(db_as_app):
    user = get_user_model().objects.create_user("outra@example.com", PASSWORD)
    create_default_contexts(user)
    return user


class Browser:
    """Navegador mínimo que percorre os mesmos passos da interface web."""

    def __init__(self):
        self.client = Client(
            enforce_csrf_checks=True, HTTP_X_FORWARDED_FOR="203.0.113.7", HTTP_USER_AGENT="teste"
        )
        self.get(f"{API}/config")
        self.secret = None

    def _headers(self):
        cookie = self.client.cookies.get("csrftoken")
        return {"X-CSRFToken": cookie.value} if cookie else {}

    def get(self, path):
        return self.client.get(path)

    def send(self, method, path, body=None):
        return getattr(self.client, method)(
            path, body or {}, content_type="application/json", headers=self._headers()
        )

    def login(self, email="dono@example.com", password=PASSWORD):
        return self.send("post", f"{API}/auth/login", {"email": email, "password": password})

    def enroll(self):
        self.send("post", f"{API}/auth/reauthenticate", {"password": PASSWORD})
        self.secret = self.get(f"{API}/account/authenticators/totp").json()["meta"]["secret"]
        return self.send("post", f"{API}/account/authenticators/totp", {"code": self.code()})

    def code(self):
        left = 30 - time.time() % 30
        if left < 1:  # o código venceria antes de chegar ao servidor
            time.sleep(left)
        counter = next(iter(totp.yield_hotp_counters_from_time()))
        value = totp.hotp_value(self.secret, counter)
        return totp.format_hotp_value(value)

    def confirm_code(self):
        cache.clear()  # o mesmo código não pode ser reutilizado; nos testes, liberamos
        return self.send("post", f"{API}/auth/2fa/reauthenticate", {"code": self.code()})


@pytest.fixture
def browser(owner):
    return Browser()


@pytest.fixture
def signed_in(browser):
    assert browser.login().status_code == 200
    assert browser.enroll().status_code == 200
    return browser
