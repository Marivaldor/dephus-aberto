import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.chat.models import Message
from apps.core.db import data_scope
from apps.voice import tasks
from apps.voice.models import Recording


@pytest.fixture
def service(settings):
    """Imita o serviço `voice`, com o mesmo protocolo."""
    heard = []

    class Fake(BaseHTTPRequestHandler):
        answer = (200, {"text": "Remarque a reunião.", "seconds": 3.2})

        def do_POST(self):
            heard.append((self.path, self.rfile.read(int(self.headers["Content-Length"]))))
            status, body = Fake.answer
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings.VOICE_URL = f"http://127.0.0.1:{server.server_port}"
    Fake.heard = heard
    yield Fake
    server.shutdown()


def dictate(browser, slug="pessoal", data=b"som", kind="audio/webm;codecs=opus"):
    sent = SimpleUploadedFile("fala", data, content_type=kind)
    url = f"/api/v1/contexts/{slug}/dictation"
    response = browser.client.post(url, {"audio": sent}, headers=browser._headers())
    # Em produção esta tela não abre transação. Aqui, um erro marcaria a do teste para desfazer.
    connection.set_rollback(False)
    return response


def prefer(browser, **fields):
    response = browser.send("patch", "/api/v1/voice", fields)
    assert response.status_code == 200, response.content
    return response.json()


def recordings(owner):
    with data_scope(owner.pk):
        return list(Recording.objects.all())


def test_text_comes_back_for_review_and_nothing_is_kept(signed_in, owner, service):
    answer = dictate(signed_in)
    assert answer.json() == {"text": "Remarque a reunião.", "seconds": 3.2, "kept": False}
    assert service.heard == [("/transcribe", b"som")]
    assert recordings(owner) == []
    with data_scope(owner.pk):
        assert not Message.objects.exists()  # ditar não envia


def test_kept_audio_is_encrypted_and_expires(signed_in, owner, service):
    assert prefer(signed_in, keep_days=7)["keep_days"] == 7
    assert dictate(signed_in).json()["kept"]
    (kept,) = recordings(owner)
    assert "som" not in kept.audio and kept.kind == "audio/webm"
    played = signed_in.get(f"/api/v1/voice/recordings/{kept.pk}")
    assert played.content == b"som" and played["Cache-Control"] == "no-store"
    assert [r["text"] for r in signed_in.get("/api/v1/voice/recordings").json()] == [kept.text]

    with data_scope(owner.pk):
        Recording.objects.update(created_at=timezone.now() - timedelta(days=2))
    tasks.sweep()
    assert len(recordings(owner)) == 1
    prefer(signed_in, keep_days=1)  # o prazo menor vale na hora
    assert recordings(owner) == []
    with data_scope(owner.pk):
        details = [e.details for e in AuditEvent.objects.filter(action__startswith="voz.")]
    assert "Remarque" not in json.dumps(details)


def test_context_without_authorization_never_keeps_audio(signed_in, owner, service):
    prefer(signed_in, keep_days=30)
    assert dictate(signed_in, "profissional").json()["kept"] is False
    assert recordings(owner) == []


def test_delete(signed_in, owner, service):
    prefer(signed_in, keep_days=30)
    for _ in range(3):
        dictate(signed_in)
    first = recordings(owner)[0]
    assert signed_in.send("delete", f"/api/v1/voice/recordings/{first.pk}").status_code == 204
    assert len(recordings(owner)) == 2
    assert signed_in.send("delete", "/api/v1/voice/recordings").status_code == 204
    assert recordings(owner) == []


def test_problems_are_explained(signed_in, service, settings):
    assert dictate(signed_in, kind="text/html").status_code == 400
    assert dictate(signed_in, data=b"").status_code == 400
    assert dictate(signed_in, "nao-existe").status_code == 404
    assert service.heard == []
    service.answer = (422, {"error": "O áudio está vazio."})
    assert dictate(signed_in).json()["detail"] == "O áudio está vazio."
    service.answer = (503, {"error": "Outro áudio está sendo transcrito."})
    assert dictate(signed_in).status_code == 503
    settings.VOICE_URL = "http://127.0.0.1:9"
    assert dictate(signed_in).status_code == 503
    prefer(signed_in, enabled=False)
    assert "desligado" in dictate(signed_in).json()["detail"]
    assert signed_in.send("patch", "/api/v1/voice", {"keep_days": 3}).status_code == 400


def test_needs_login(browser):
    assert browser.get("/api/v1/voice").status_code in (401, 403)
