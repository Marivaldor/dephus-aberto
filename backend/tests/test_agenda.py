from datetime import timedelta

from django.utils import timezone

from apps.agenda.models import Event
from apps.core.db import activate_scope

EVENTS = "/api/v1/contexts/pessoal/events"


def body(**changes):
    start = timezone.now() + timedelta(days=1)
    return {
        "title": "Consulta",
        "starts_at": start.isoformat(),
        "ends_at": (start + timedelta(hours=1)).isoformat(),
        **changes,
    }


def test_create_change_and_delete(signed_in):
    created = signed_in.send("post", EVENTS, body())
    assert created.status_code == 201
    path = f"/api/v1/events/{created.json()['id']}"
    assert signed_in.send("patch", path, {"confirmed": False}).json()["confirmed"] is False
    assert [e["title"] for e in signed_in.get("/api/v1/events").json()] == ["Consulta"]
    assert signed_in.send("delete", path).status_code == 204
    assert signed_in.get("/api/v1/events").json() == []


def test_end_must_come_after_start(signed_in):
    earlier = (timezone.now() - timedelta(days=3)).isoformat()
    assert signed_in.send("post", EVENTS, body(ends_at=earlier)).status_code == 400
    created = signed_in.send("post", EVENTS, body()).json()
    answer = signed_in.send("patch", f"/api/v1/events/{created['id']}", {"ends_at": earlier})
    assert answer.status_code == 400


def test_another_person_sees_nothing(signed_in, other_user):
    created = signed_in.send("post", EVENTS, body()).json()
    activate_scope(other_user.pk)
    assert not Event.objects.filter(pk=created["id"]).exists()
