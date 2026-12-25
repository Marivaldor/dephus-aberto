"""Notificações no celular: só a quantidade, só para sessões vivas, sem encher a tela."""

import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from allauth.usersessions.models import UserSession
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.contexts.models import Context
from apps.core.db import activate_scope
from apps.notifications import services as notifications
from apps.notifications.models import Kind, Notification, NotificationSettings
from apps.policy import gate
from apps.push import sender, simulated, tasks
from apps.push.models import Connection, Device, Sent, State
from tests.test_app import phone  # noqa: F401

URL = "/api/v1/push"
KEY, APP = simulated.key_file(), simulated.app_file()
FID = "aparelho-ficticio-1"


@pytest.fixture(autouse=True)
def fast(monkeypatch, settings, owner):
    settings.AI_SIMULATED = True
    monkeypatch.setattr(tasks.run, "delay", lambda *args: None)
    activate_scope(owner.pk)
    NotificationSettings.objects.create(
        owner=owner, quiet_start="00:00", quiet_end="00:00", daily_limit=100
    )


@pytest.fixture
def ready(signed_in, phone):  # noqa: F811
    signed_in.confirm_code()
    assert signed_in.send("put", URL, {"key": KEY, "app": APP}).status_code == 200
    register(phone)
    return phone


def register(phone, fid=FID):  # noqa: F811
    answer = phone.send("put", f"{URL}/device", {"fid": fid, "name": "Dephus Android"})
    assert answer.status_code == 204, answer.content


def warn(slug="pessoal", title="Assunto particular", **options):
    context = Context.objects.get(slug=slug)
    return notifications.notify(context, kind=Kind.ALERT, title=title, source="teste", **options)


def cycle(owner):
    sender.run(owner.pk)
    activate_scope(owner.pk)
    return simulated.sent()


def test_phone_receives_only_the_amount(ready, owner):
    warn(), warn(body="Detalhe particular")
    [message] = cycle(owner)
    assert message["fid"] == FID
    assert message["notification"] == {"title": "Dephus", "body": "Você tem 2 avisos novos."}
    assert "particular" not in json.dumps(message)
    assert message["android"]["collapseKey"] and message["android"]["notification"]["tag"]
    assert len(cycle(owner)) == 1  # o mesmo aviso não toca de novo
    warn()
    assert cycle(owner)[1]["notification"]["body"] == "Você tem 1 aviso novo."


def test_what_does_not_ring(ready, owner):
    Context.objects.filter(slug="desenvolvimento").update(
        requires_authorization=True, authorization_reference="Parecer 1"
    )
    warn("desenvolvimento")
    warn(defer=True)
    read = warn()
    Notification.objects.filter(pk=read.pk).update(read_at=timezone.now())
    old = warn()
    Notification.objects.filter(pk=old.pk).update(delivered_at=timezone.now() - timedelta(hours=2))
    assert cycle(owner) == []
    warn()
    gate.stop(owner.pk)
    assert cycle(owner) == []


def test_ended_session_stops_receiving(ready, owner, signed_in):
    session = UserSession.objects.get(user_agent="Dephus Android")
    session.end()
    warn()
    assert cycle(owner) == [] and not Device.objects.exists()


def test_new_login_on_the_same_phone_replaces_the_device(ready, owner):
    before = Device.objects.get().session
    assert ready.send("delete", f"{URL}/device").status_code == 204
    activate_scope(owner.pk)
    assert not Device.objects.exists()
    register(ready)
    register(ready)
    register(ready, "aparelho-ficticio-2")
    activate_scope(owner.pk)
    assert [(d.fid, d.session) for d in Device.objects.all()] == [("aparelho-ficticio-2", before)]


def test_uninstalled_app_leaves_the_list(ready, owner):
    register(ready, "desinstalado-1234")
    warn()
    assert cycle(owner) == [] and not Device.objects.exists()
    assert Connection.objects.get().state == State.READY


@pytest.mark.parametrize("status,code", [(503, "UNAVAILABLE"), (429, "QUOTA_EXCEEDED")])
def test_passing_failure_waits_and_tries_again(ready, owner, status, code):
    warn()
    simulated.fail(status, code, {"retry-after": "90"})
    assert cycle(owner) == [] and not Sent.objects.exists()
    wait = Connection.objects.get().retry_at - timezone.now()
    assert timedelta(seconds=80) < wait <= timedelta(seconds=90)
    assert cycle(owner) == []  # ainda na pausa
    Connection.objects.update(retry_at=timezone.now())
    assert len(cycle(owner)) == 1
    assert Connection.objects.get().error == ""


def test_refused_key_suspends_until_a_new_one(ready, owner, signed_in):
    warn()
    simulated.fail(403, "PERMISSION_DENIED")
    cycle(owner)
    assert signed_in.get(URL).json()["state"] == "suspenso"
    assert AuditEvent.objects.filter(action="celular.chave_recusada").exists()
    assert signed_in.send("put", URL, {"key": KEY, "app": APP}).json()["state"] == "pronto"
    activate_scope(owner.pk)
    assert Device.objects.count() == 1  # mesmo projeto: o aparelho continua registrado
    assert cycle(owner) == []  # o que esperava com a chave antiga já está no painel


def test_one_refused_device_does_not_stop_the_others(ready, owner, signed_in):
    Device.objects.update(fid="recusado-1234")
    session = UserSession.objects.exclude(user_agent="Dephus Android").first()
    Device.objects.create(owner=owner, session=session.pk, fid=FID, name="Outro")
    warn()
    assert [m["fid"] for m in cycle(owner)] == [FID]
    assert "não aceitou" in Connection.objects.get().error and Sent.objects.count() == 1


def test_test_button(ready, owner, signed_in):
    assert signed_in.send("post", f"{URL}/test").json()["testing"]
    assert len(cycle(owner)) == 1
    assert not signed_in.get(URL).json()["testing"]


def test_configuration_is_checked(signed_in, phone, owner):  # noqa: F811
    assert phone.send("get", f"{URL}/device").json() == {"options": None}
    refused = phone.send("put", f"{URL}/device", {"fid": FID})
    assert refused.status_code == 400
    signed_in.confirm_code()
    wrong = [
        ({"key": "{}", "app": APP}, "conta de serviço"),
        ({"key": KEY, "app": "[]"}, "google-services.json"),
        ({"key": KEY, "app": simulated.app_file(package="outro.aplicativo")}, "app.dephus.dephus"),
        ({"key": KEY, "app": simulated.app_file(project="outro-projeto")}, "projetos diferentes"),
    ]
    for body, text in wrong:
        answer = signed_in.send("put", URL, body)
        assert answer.status_code == 400 and text in answer.json()["detail"], text
    answer = signed_in.send("put", URL, {"key": KEY, "app": APP})
    assert "private_key" not in answer.content.decode() and "chave-publica" not in str(
        answer.json()
    )
    options = phone.send("get", f"{URL}/device").json()["options"]
    assert options["projectId"] == simulated.PROJECT and set(options) == {
        "projectId",
        "messagingSenderId",
        "appId",
        "apiKey",
    }
    assert signed_in.send("delete", URL).json()["state"] == ""
    activate_scope(owner.pk)
    assert "PRIVATE" not in str(list(AuditEvent.objects.values_list("details", flat=True)))


def test_changed_connection_during_the_send_marks_nothing(ready, owner, monkeypatch):
    warn()

    def swap(*args):
        Connection.objects.update(key="outra")

    monkeypatch.setattr(sender.Sender, "send", swap)
    cycle(owner)
    assert not Sent.objects.exists()


def test_real_address_and_body(ready, owner, settings):
    """Contra um servidor local que responde como o Google."""
    seen = []

    class Google(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.path, self.headers["Authorization"], body))
            data = b'{"access_token": "abc"}' if self.path == "/token" else b'{"name": "x"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Google)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    settings.AI_SIMULATED = False
    settings.GOOGLE_TOKEN_URL, settings.FIREBASE_URL = f"{base}/token", f"{base}/v1"
    warn()
    cycle(owner)
    server.shutdown()
    path, authorization, body = seen[1]
    assert path == "/v1/projects/projeto-ficticio/messages:send"
    assert authorization == "Bearer abc"
    assert json.loads(body)["message"]["fid"] == FID
    assert Sent.objects.count() == 1
