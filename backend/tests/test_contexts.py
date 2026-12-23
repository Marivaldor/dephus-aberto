from apps.audit.models import AuditEvent
from apps.contexts.models import Context
from apps.core.db import data_scope

WORK = "/api/v1/contexts/profissional"


def test_contexts_start_with_external_ai_blocked(signed_in):
    data = signed_in.get("/api/v1/contexts").json()
    assert [c["slug"] for c in data] == [
        "pessoal",
        "profissional",
        "empresa",
        "desenvolvimento",
        "infraestrutura",
    ]
    assert not any(c["external_ai_allowed"] for c in data)


def test_change_requires_recent_second_factor(signed_in):
    response = signed_in.send("patch", WORK, {"autonomy_level": 0})
    assert response.status_code == 403
    assert response.json()["code"] == "reauthentication_required"


def test_change_is_saved_and_audited(signed_in, owner):
    assert signed_in.confirm_code().status_code == 200
    response = signed_in.send("patch", "/api/v1/contexts/pessoal", {"external_ai_allowed": True})
    assert response.status_code == 200
    with data_scope(owner.pk):
        assert Context.objects.get(slug="pessoal").external_ai_allowed
        event = AuditEvent.objects.get(action="contexto.alterado")
        assert event.details == {"external_ai_allowed": {"de": False, "para": True}}
        assert event.ip == "203.0.113.7"


def test_work_context_needs_a_formal_authorization_reference(signed_in):
    signed_in.confirm_code()
    denied = signed_in.send("patch", WORK, {"external_ai_allowed": True})
    assert denied.status_code == 400
    assert "authorization_reference" in denied.json()
    allowed = signed_in.send(
        "patch", WORK, {"external_ai_allowed": True, "authorization_reference": "Ofício 1/2027"}
    )
    assert allowed.status_code == 200
    removed = signed_in.send("patch", WORK, {"authorization_reference": " "})
    assert removed.status_code == 400


def test_invalid_autonomy_level_is_refused(signed_in):
    signed_in.confirm_code()
    assert signed_in.send("patch", WORK, {"autonomy_level": 9}).status_code == 400


def test_audit_endpoint_lists_events(signed_in):
    results = signed_in.get("/api/v1/audit").json()["results"]
    assert {"login.sucesso", "segundo_fator.ativado"} <= {e["action"] for e in results}


def test_health(client, db_as_app):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json()["status"] == "ok"


def test_not_ready_when_role_bypasses_isolation(client, db_as_app, monkeypatch):
    monkeypatch.setattr("apps.core.health.isolation_problems", lambda: ["problema"])
    assert client.get("/readyz").status_code == 503
