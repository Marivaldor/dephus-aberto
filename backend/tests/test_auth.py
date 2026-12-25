import pytest
from allauth.mfa.models import Authenticator
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client

from apps.audit.models import AuditEvent
from apps.core.db import activate_scope
from tests.conftest import API, PASSWORD, Browser


def actions(user):
    activate_scope(user.pk)
    return list(AuditEvent.objects.values_list("action", flat=True))


def test_api_requires_login(browser):
    response = browser.get("/api/v1/me")
    assert response.status_code == 401


def test_wrong_password_is_refused_and_audited(browser, owner):
    assert browser.login(password="errada").status_code == 400
    assert "login.falha" in actions(owner)


def test_password_alone_does_not_open_the_api(browser):
    assert browser.login().status_code == 200
    response = browser.get("/api/v1/me")
    assert response.status_code == 403
    assert response.json()["code"] == "second_factor_required"


def test_enrollment_requires_password_confirmation(browser):
    browser.login()
    url = f"{API}/account/authenticators/totp"
    browser.secret = browser.get(url).json()["meta"]["secret"]
    assert browser.send("post", url, {"code": browser.code()}).status_code == 401
    assert not Authenticator.objects.exists()


def test_enrollment_opens_the_api_and_encrypts_the_secret(signed_in, owner):
    assert signed_in.get("/api/v1/me").json()["email"] == "dono@example.com"
    stored = Authenticator.objects.get(user=owner, type="totp").data["secret"]
    assert signed_in.secret not in stored
    assert "segundo_fator.ativado" in actions(owner)


def test_next_login_demands_the_code(signed_in):
    other = Browser()
    other.secret = signed_in.secret
    assert other.login().status_code == 401
    assert other.get("/api/v1/me").status_code == 401
    wrong = other.send("post", f"{API}/auth/2fa/authenticate", {"code": "000000"})
    assert wrong.status_code == 400
    cache.clear()
    ok = other.send("post", f"{API}/auth/2fa/authenticate", {"code": other.code()})
    assert ok.status_code == 200
    assert other.get("/api/v1/me").status_code == 200


def test_session_without_second_factor_is_not_promoted_by_another(browser):
    """Uma sessão aberta só com senha continua barrada quando outra ativa o segundo fator."""
    stale = Browser()
    stale.login()
    browser.login()
    browser.enroll()
    assert browser.get("/api/v1/me").status_code == 200
    assert stale.get("/api/v1/me").status_code == 403


def test_remote_session_can_be_ended(signed_in, owner):
    other = Browser()
    other.secret = signed_in.secret
    other.login()
    cache.clear()
    other.send("post", f"{API}/auth/2fa/authenticate", {"code": other.code()})
    assert other.get("/api/v1/me").status_code == 200

    sessions = signed_in.get(f"{API}/auth/sessions").json()["data"]
    remote = [s["id"] for s in sessions if not s["is_current"]]
    assert len(remote) == 1
    assert signed_in.send("delete", f"{API}/auth/sessions", {"sessions": remote}).status_code == 200
    assert other.get("/api/v1/me").status_code == 401
    assert signed_in.get("/api/v1/me").status_code == 200
    assert "sessao.encerrada" in actions(owner)


def test_signup_is_closed(browser):
    response = browser.send(
        "post", f"{API}/auth/signup", {"email": "x@example.com", "password": "outra-senha-longa-1"}
    )
    assert response.status_code == 403


def test_csrf_is_enforced(signed_in):
    response = signed_in.client.patch(
        "/api/v1/contexts/pessoal", {"name": "x"}, content_type="application/json"
    )
    assert response.status_code == 403


def test_login_is_rate_limited(browser):
    codes = [browser.login(password="errada").status_code for _ in range(12)]
    assert 429 in codes or "too_many_login_attempts" in browser.login().content.decode()


def test_terminal_reset_ends_sessions_and_asks_for_new_enrollment(signed_in, owner):
    call_command("reset_second_factor", owner.email)
    assert not Authenticator.objects.exists()
    assert signed_in.get("/api/v1/me").status_code == 401


@pytest.mark.parametrize("path", ["/_allauth/browser/v1/auth/login", "/api/v1/contexts"])
def test_local_port_behind_a_proxy_points_to_the_right_address(owner, settings, path):
    settings.ALLAUTH_TRUSTED_PROXY_COUNT = 2
    settings.PUBLIC_URL = "https://dephus.example"
    client = Client()
    body = {"email": owner.email, "password": PASSWORD}
    order = {"data": body, "content_type": "application/json"}
    direct = client.post(path, headers={"x-forwarded-for": "172.18.0.1"}, **order)
    assert direct.status_code == 403 and "https://dephus.example" in direct.json()["detail"]
    proxied = client.post(path, headers={"x-forwarded-for": "203.0.113.7, 172.18.0.1"}, **order)
    assert "https://dephus.example" not in proxied.content.decode()
    assert proxied.status_code < 500
    healthy = Client().get("/healthz", headers={"x-forwarded-for": "172.18.0.1"})
    assert healthy.status_code == 200
