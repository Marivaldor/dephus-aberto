from datetime import datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.utils import timezone

from apps.ai.models import AISettings, UsageRecord
from apps.audit.models import AuditEvent
from apps.chat.models import Conversation
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import activate_scope, data_scope
from apps.heartbeat import collectors, engine
from apps.heartbeat.collectors import Action, Observation
from apps.heartbeat.models import HeartbeatRun, Outcome, Signal
from apps.notifications import services as notifications
from apps.notifications.models import Hold, Notification, NotificationSettings
from apps.policy import gate, tools
from apps.policy.models import ActionRequest, Status
from apps.policy.tasks import execute_action
from apps.todo.models import Task

NOON = time(12, 0)


@pytest.fixture(autouse=True)
def queue(monkeypatch):
    jobs = []
    monkeypatch.setattr(execute_action, "delay", lambda *args: jobs.append(args))
    return jobs


@pytest.fixture(autouse=True)
def quiet_machine(monkeypatch):
    """A máquina de teste não deve gerar sinais por conta própria."""
    use_disk(monkeypatch, 10)
    monkeypatch.setitem(
        collectors.COLLECTORS,
        "memoria",
        SimpleNamespace(**{**vars(collectors.COLLECTORS["memoria"]), "read": lambda *a: []}),
    )


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Relógio de parede ao meio-dia, para o silêncio não depender da hora do teste."""
    state = SimpleNamespace(now=datetime.combine(timezone.localdate(), NOON).astimezone())
    monkeypatch.setattr("django.utils.timezone.now", lambda: state.now)
    return state


def use_disk(monkeypatch, percent):
    stats = SimpleNamespace(
        f_blocks=1000, f_bfree=1000 - percent * 10, f_bavail=1000 - percent * 10, f_frsize=1024**3
    )
    monkeypatch.setattr(collectors.os, "statvfs", lambda path: stats)


@pytest.fixture
def owner(owner):
    """Contextos nascem no nível Assistente. Aprovações só existem a partir do Copiloto."""
    activate_scope(owner.pk)
    Context.objects.update(autonomy_level=AutonomyLevel.COPILOT)
    return owner


def drain(queue):
    while queue:
        execute_action(*queue.pop(0))


def context(owner, slug="pessoal", **changes):
    activate_scope(owner.pk)
    found = Context.objects.get(slug=slug)
    if changes:
        Context.objects.filter(pk=found.pk).update(**changes)
        found.refresh_from_db()
    return found


def late_task(owner, title="Pagar boleto", slug="pessoal", days=2):
    where = context(owner, slug)
    due = timezone.localdate() - timedelta(days=days)
    return Task.objects.create(owner=owner, context=where, title=title, due_date=due)


def collect(owner):
    assert engine.collect(owner.pk)
    activate_scope(owner.pk)


# Coleta e decisão


def test_disk_alerts_once_until_it_gets_worse(owner, monkeypatch):
    use_disk(monkeypatch, 86)
    collect(owner)
    use_disk(monkeypatch, 88)
    for _ in range(5):
        collect(owner)
    signal = Signal.objects.get()
    assert (Notification.objects.count(), signal.occurrences) == (1, 6)
    assert "88%" in signal.title  # o número acompanha, sem novo aviso

    use_disk(monkeypatch, 96)
    collect(owner)
    assert [n.critical for n in Notification.objects.order_by("created_at")] == [False, True]

    use_disk(monkeypatch, 83)  # dentro da folga: continua aberto
    collect(owner)
    assert Signal.objects.get().resolved_at is None
    use_disk(monkeypatch, 80)
    collect(owner)
    assert Signal.objects.get().resolved_at
    use_disk(monkeypatch, 90)
    collect(owner)
    assert (Signal.objects.count(), Notification.objects.count()) == (2, 3)


def test_failing_collector_does_not_stop_others_or_close_its_signals(owner, monkeypatch):
    use_disk(monkeypatch, 90)
    collect(owner)
    late_task(owner)

    def broken(path):
        raise OSError("disco indisponível")

    monkeypatch.setattr(collectors.os, "statvfs", broken)
    collect(owner)
    assert HeartbeatRun.objects.filter(failures=["disco"]).count() == 1
    assert Signal.objects.get(collector="disco").resolved_at is None
    assert Signal.objects.filter(collector="tarefas-atrasadas").exists()


@pytest.mark.parametrize(
    ("points", "autonomy", "alone", "action", "expected"),
    [
        (10, 2, False, True, Outcome.IGNORE),
        (30, 2, False, True, Outcome.TRACK),
        (50, 2, False, False, Outcome.SUMMARY),
        (90, 0, False, True, Outcome.SUMMARY),
        (70, 2, False, False, Outcome.NOTIFY),
        (70, 1, False, True, Outcome.SUGGEST),
        (70, 2, False, True, Outcome.ASK),
        (70, 3, True, True, Outcome.ACT),
    ],
)
def test_the_seven_outcomes(points, autonomy, alone, action, expected):
    seen = Observation("x", "x", action=Action("x", {}, "x", []) if action else None)
    assert engine.decide(seen, points, autonomy, alone)[0] == expected


def test_ai_cost_warns_near_the_limit(owner):
    where = context(owner)
    AISettings.objects.create(owner=owner, monthly_limit_usd=Decimal(10))
    usage = UsageRecord.objects.create(
        owner=owner, context_id=where.pk, agent="a", task="b", model="m", cost_usd=Decimal("8.5")
    )
    collect(owner)
    collect(owner)
    assert "85%" in Notification.objects.get().title
    UsageRecord.objects.filter(pk=usage.pk).update(cost_usd=10)
    collect(owner)
    assert Notification.objects.count() == 2


def test_signals_stay_in_their_context(owner, other_user):
    late_task(owner, "Assunto do trabalho", slug="profissional")
    collect(owner)
    with data_scope(owner.pk, context(owner, "empresa").pk):
        assert not Signal.objects.exists() and not Notification.objects.exists()
        assert not ActionRequest.objects.exists() and not Task.objects.exists()
    with data_scope(other_user.pk):
        assert not Signal.objects.exists() and not ActionRequest.objects.exists()


def test_feedback_silences_a_subject_but_never_a_critical_one(signed_in, owner, monkeypatch):
    use_disk(monkeypatch, 86)
    collect(owner)
    notice = signed_in.get("/api/v1/notifications").json()["items"][0]
    url = f"/api/v1/notifications/{notice['id']}"
    assert signed_in.send("patch", url, {"feedback": -1}).status_code == 200
    activate_scope(owner.pk)
    Notification.objects.create(
        owner=owner,
        context=context(owner),
        kind="alerta",
        title="Outro",
        source="disco",
        deliver_at=timezone.now(),
        feedback=-1,
    )
    use_disk(monkeypatch, 10)
    collect(owner)
    use_disk(monkeypatch, 86)
    collect(owner)
    # Dois "menos disso" tiram 40 pontos: o assunto passa a esperar o resumo.
    assert Notification.objects.get(delivered_at=None, feedback=None).hold == Hold.SUMMARY
    use_disk(monkeypatch, 97)
    collect(owner)
    assert Notification.objects.filter(critical=True).count() == 1


# Entrega


def test_quiet_hours_hold_common_alerts_and_group_them_later(owner, monkeypatch, clock):
    clock.now = clock.now.replace(hour=23)
    use_disk(monkeypatch, 86)
    late_task(owner)
    collect(owner)
    assert set(Notification.objects.values_list("hold", "delivered_at")) == {(Hold.QUIET, None)}
    use_disk(monkeypatch, 96)
    collect(owner)
    # O crítico fura o silêncio e substitui o aviso comum do mesmo assunto.
    assert Notification.objects.exclude(delivered_at=None).get().critical
    late_task(owner, "Outra", slug="empresa")
    collect(owner)

    clock.now += timedelta(hours=7)
    engine.tick(owner.pk)
    activate_scope(owner.pk)
    assert Notification.objects.filter(delivered_at=None).count() == 2
    clock.now += timedelta(hours=1, minutes=1)
    engine.tick(owner.pk)
    activate_scope(owner.pk)
    together = Notification.objects.exclude(batch=None)
    assert (together.count(), together.values("batch").distinct().count()) == (2, 1)


def test_held_alert_is_withdrawn_when_the_situation_ends(owner, monkeypatch, clock):
    clock.now = clock.now.replace(hour=23)
    use_disk(monkeypatch, 86)
    collect(owner)
    use_disk(monkeypatch, 50)
    collect(owner)
    assert not Notification.objects.exists()


def test_daily_limit(owner):
    where = context(owner)
    NotificationSettings.objects.create(owner=owner, daily_limit=2)
    for n in range(3):
        notifications.notify(where, kind="alerta", title=str(n), source="x")
    notifications.notify(where, kind="alerta", title="crítico", source="x", critical=True)
    holds = dict(Notification.objects.values_list("title", "hold"))
    assert holds == {"0": "", "1": "", "2": Hold.LIMIT, "crítico": ""}


@pytest.mark.parametrize(
    ("start", "end", "hour", "quiet"),
    [(22, 7, 23, True), (22, 7, 6, True), (22, 7, 7, False), (12, 14, 13, True), (7, 7, 7, False)],
)
def test_quiet_window(start, end, hour, quiet):
    settings = NotificationSettings(quiet_start=time(start), quiet_end=time(end))
    assert notifications.is_quiet(settings, datetime(2026, 12, 23, hour)) is quiet


# Aprovações e parada geral


def pending(browser):
    return browser.get("/api/v1/actions").json()["pending"]


def approve(browser, action, fingerprint=None):
    body = {"fingerprint": fingerprint or action["fingerprint"]}
    return browser.send("post", f"/api/v1/actions/{action['id']}/approve", body)


def test_action_waits_for_approval_and_runs_once(signed_in, owner, queue):
    task = late_task(owner)
    collect(owner)
    collect(owner)
    drain(queue)
    [action] = pending(signed_in)
    assert "Pagar boleto" in action["preview"][0]
    activate_scope(owner.pk)
    task.refresh_from_db()
    assert task.due_date < timezone.localdate()  # nada muda sem aprovação

    assert approve(signed_in, action).status_code == 200
    assert approve(signed_in, action).status_code == 400
    job = queue[0]
    drain(queue)
    activate_scope(owner.pk)
    task.refresh_from_db()
    assert task.due_date > timezone.localdate()
    Task.objects.filter(pk=task.pk).update(due_date=timezone.localdate() - timedelta(days=9))
    execute_action(*job)  # entrega repetida da fila
    activate_scope(owner.pk)
    task.refresh_from_db()
    assert task.due_date < timezone.localdate()
    actions = AuditEvent.objects.filter(action__startswith="acao.").values_list("action", flat=True)
    assert sorted(actions) == ["acao.aprovada", "acao.executada", "acao.preparada"]
    assert "boleto" not in str(list(AuditEvent.objects.values_list("details", "target")))


def test_worker_dying_mid_action_undoes_it_and_runs_again(signed_in, owner, queue, monkeypatch):
    task = late_task(owner)
    collect(owner)
    approve(signed_in, pending(signed_in)[0])
    job = queue.pop()
    tool = tools.get("tarefas.reagendar")
    runs = []

    def dies(where, arguments):
        runs.append(tool.run(where, arguments))
        raise SystemExit

    monkeypatch.setitem(tools._tools, tool.key, SimpleNamespace(**{**vars(tool), "run": dies}))
    with pytest.raises(SystemExit):
        execute_action(*job)
    activate_scope(owner.pk)
    task.refresh_from_db()
    assert runs and task.due_date < timezone.localdate()
    monkeypatch.setitem(tools._tools, tool.key, tool)
    monkeypatch.setattr(gate, "timedelta", lambda **k: timedelta(0))
    engine.tick(owner.pk)
    drain(queue)
    activate_scope(owner.pk)
    assert ActionRequest.objects.get().status == Status.DONE


def test_changed_arguments_are_never_executed(signed_in, owner, queue):
    late_task(owner)
    collect(owner)
    [action] = pending(signed_in)
    assert approve(signed_in, action, "0" * 64).status_code == 400
    approve(signed_in, action)
    activate_scope(owner.pk)
    ActionRequest.objects.update(arguments={"tarefas": [], "data": "2030-01-01"})
    drain(queue)
    activate_scope(owner.pk)
    assert ActionRequest.objects.get().status == Status.CANCELLED


def test_new_item_replaces_the_previous_request(signed_in, owner):
    late_task(owner)
    collect(owner)
    late_task(owner, "Enviar relatório")
    collect(owner)
    [action] = pending(signed_in)
    assert len(action["preview"]) == 2


def test_request_expires(signed_in, owner, clock):
    late_task(owner)
    collect(owner)
    assert len(pending(signed_in)) == 1
    clock.now += timedelta(hours=49)
    activate_scope(owner.pk)
    engine.tick(owner.pk)
    activate_scope(owner.pk)
    assert ActionRequest.objects.get().status == Status.EXPIRED


def test_solved_situation_cancels_the_request(signed_in, owner):
    task = late_task(owner)
    collect(owner)
    signed_in.send("patch", f"/api/v1/tasks/{task.pk}", {"done": True})
    collect(owner)
    assert pending(signed_in) == []


def test_standing_authorization_needs_level_three_and_second_factor(signed_in, owner, queue):
    body = {"context": "pessoal", "tool": "tarefas.reagendar", "allowed": True}
    assert signed_in.send("put", "/api/v1/authorizations", body).status_code == 403
    signed_in.confirm_code()
    assert signed_in.send("put", "/api/v1/authorizations", body).status_code == 204
    destructive = {**body, "tool": "conversas.excluir_antigas"}
    assert signed_in.send("put", "/api/v1/authorizations", destructive).status_code == 400

    task = late_task(owner)
    collect(owner)  # nível Copiloto: ainda pergunta
    assert len(pending(signed_in)) == 1 and not queue
    context(owner, autonomy_level=3)
    late_task(owner, "Outra")
    collect(owner)
    drain(queue)
    activate_scope(owner.pk)
    task.refresh_from_db()
    assert task.due_date > timezone.localdate()
    assert ActionRequest.objects.get(status=Status.DONE).automatic


def test_retention_always_asks_with_second_factor(signed_in, owner, queue, clock):
    where = context(owner, retention_days=30, autonomy_level=4)
    old = Conversation.objects.create(owner=owner, context=where, title="Assunto antigo")
    back = Conversation.objects.create(owner=owner, context=where, title="Retomada")
    new = Conversation.objects.create(owner=owner, context=where, title="Recente")
    past = timezone.now() - timedelta(days=31)
    Conversation.objects.filter(pk__in=[old.pk, back.pk]).update(updated_at=past)
    collect(owner)
    [action] = pending(signed_in)
    assert len(action["preview"]) == 2
    assert approve(signed_in, action).json()["code"] == "reauthentication_required"
    signed_in.confirm_code()
    assert approve(signed_in, action).status_code == 200
    activate_scope(owner.pk)
    Conversation.objects.filter(pk=back.pk).update(updated_at=timezone.now())
    drain(queue)
    activate_scope(owner.pk)
    assert set(Conversation.objects.values_list("pk", flat=True)) == {back.pk, new.pk}
    done = ActionRequest.objects.get()
    assert done.status == Status.DONE and done.preview == []


def test_general_stop_blocks_everything_until_resumed(signed_in, owner, queue):
    task = late_task(owner)
    collect(owner)
    [action] = pending(signed_in)
    approve(signed_in, action)
    job = queue.pop()
    assert signed_in.send("post", "/api/v1/stop").status_code == 204  # sem segundo fator
    execute_action(*job)
    assert engine.collect(owner.pk) is False
    activate_scope(owner.pk)
    task.refresh_from_db()
    assert task.due_date < timezone.localdate()
    assert ActionRequest.objects.get().status == Status.CANCELLED
    assert signed_in.send("post", "/api/v1/heartbeat").status_code == 400
    assert (
        gate.propose(context(owner), "tarefas.reagendar", {}, summary="", preview=[], source="x")
        is None
    )

    with transaction.atomic():  # a recusa desfaz a transação da requisição, não a do teste
        assert signed_in.send("delete", "/api/v1/stop").status_code == 403
    signed_in.confirm_code()
    assert signed_in.send("delete", "/api/v1/stop").status_code == 204
    assert signed_in.get("/api/v1/stop").json() == {"stopped_at": None}
    collect(owner)


def test_stop_during_execution_undoes_the_action(signed_in, owner, queue, monkeypatch):
    task = late_task(owner)
    collect(owner)
    approve(signed_in, pending(signed_in)[0])
    tool = tools.get("tarefas.reagendar")

    def stopped_meanwhile(where, arguments):
        result = tool.run(where, arguments)
        monkeypatch.setattr(gate, "is_stopped", lambda owner_id: True)
        return result

    fake = SimpleNamespace(**{**vars(tool), "run": stopped_meanwhile})
    monkeypatch.setitem(tools._tools, tool.key, fake)
    drain(queue)
    activate_scope(owner.pk)
    task.refresh_from_db()
    assert task.due_date < timezone.localdate()
    assert ActionRequest.objects.get().status == Status.CANCELLED


def test_rules_are_validated_and_can_be_disabled(signed_in, owner, monkeypatch):
    url = "/api/v1/heartbeat/collectors/disco"
    assert signed_in.send("patch", url, {"threshold": 101}).status_code == 400
    assert signed_in.send("patch", url, {"threshold": 5}).status_code == 204
    collect(owner)
    data = signed_in.get("/api/v1/heartbeat").json()
    assert [s["collector"] for s in data["open"]] == ["disco"]
    status = signed_in.get("/api/v1/status").json()
    assert status == {"unread": 1, "pending": 0, "stopped_at": None}
    signed_in.send("patch", url, {"enabled": False})
    collect(owner)
    assert signed_in.get("/api/v1/heartbeat").json()["open"] == []
