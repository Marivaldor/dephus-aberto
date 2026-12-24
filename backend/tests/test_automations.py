from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.agenda.models import Event
from apps.ai.models import AISettings
from apps.audit.models import AuditEvent
from apps.automations import reports, services, tasks
from apps.automations.definition import Invalid, Schedule, of, parse
from apps.automations.models import Automation, Run, RunStatus
from apps.automations.schedule import last_until, next_after
from apps.automations.templates import TEMPLATES
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import activate_scope, data_scope
from apps.heartbeat import engine
from apps.notifications.models import Hold, Notification
from apps.policy import gate
from apps.policy.models import ActionRequest, Status, ToolAuthorization
from apps.policy.tasks import execute_action
from apps.todo.models import Task
from apps.todo.services import CREATE

DAILY = {"type": "horario", "time": "08:00", "weekdays": [0, 1, 2, 3, 4, 5, 6]}
NOTICE = {"type": "aviso", "title": "Olhar o painel"}
TASK = {"type": "tarefa", "title": "Conferir backup", "due_in_days": 1}


def at(hour, minute=0, day=9):
    """9 de dezembro de 2026 é uma quarta-feira."""
    return timezone.make_aware(datetime(2026, 12, day, hour, minute))


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = SimpleNamespace(now=at(7))
    monkeypatch.setattr("django.utils.timezone.now", lambda: state.now)
    return state


@pytest.fixture(autouse=True)
def queue(monkeypatch):
    jobs = []
    monkeypatch.setattr(execute_action, "delay", lambda *args: jobs.append(args))
    return jobs


def context(owner, slug="pessoal", **changes):
    activate_scope(owner.pk)
    if changes:
        Context.objects.filter(slug=slug).update(**changes)
    return Context.objects.get(slug=slug)


def automation(owner, *actions, trigger=DAILY, conditions=(), slug="pessoal", enabled=True):
    where = context(owner, slug)
    data = {
        "name": "Rotina",
        "trigger": trigger,
        "conditions": list(conditions),
        "actions": list(actions or [NOTICE]),
    }
    found = Automation.objects.create(owner=owner, context=where, **parse(data, slug).model_dump())
    if enabled:
        services.set_enabled(found, True)
    return found


def tick(owner):
    services.run_due(owner.pk)
    activate_scope(owner.pk)


def runs(status=None):
    found = Run.objects.order_by("due_at")
    return list(found.filter(status=status) if status else found)


def notices():
    return list(Notification.objects.filter(source="automacao").order_by("created_at"))


def body(**changes):
    return {"name": "Rotina", "trigger": DAILY, "conditions": [], "actions": [NOTICE], **changes}


# Horários


@pytest.mark.parametrize(
    "trigger, now, expected",
    [
        ({"weekdays": [4], "time": "16:00"}, at(7), at(16, day=11)),
        ({"weekdays": [2], "time": "08:00"}, at(7), at(8)),
        ({"weekdays": [2], "time": "08:00"}, at(8), at(8, day=16)),
        ({"month_day": 31, "time": "08:00"}, at(9, day=31), at(8, day=31) + timedelta(days=31)),
    ],
)
def test_next_run(trigger, now, expected):
    assert next_after(Schedule(type="horario", **trigger), now) == expected


def test_last_day_of_shorter_months():
    trigger = Schedule(type="horario", month_day=31, time="08:00")
    february = timezone.make_aware(datetime(2027, 2, 10, 12))
    assert timezone.localtime(next_after(trigger, february)).day == 28
    assert timezone.localtime(last_until(trigger, february)).date().isoformat() == "2027-01-31"


def test_times_are_in_brasilia_even_near_midnight():
    trigger = Schedule(type="horario", weekdays=[2], time="23:30")
    found = next_after(trigger, at(7))
    assert found.utctimetuple()[2:5] == (10, 2, 30)  # 02:30 UTC do dia 10


# Formato


@pytest.mark.parametrize(
    "changes, slug, message",
    [
        ({"trigger": {"type": "horario", "time": "08:00"}}, "pessoal", "dias da semana"),
        ({"trigger": {**DAILY, "time": "25:00"}}, "pessoal", "horário"),
        ({"actions": []}, "pessoal", "ações"),
        ({"actions": [{"type": "comando", "title": "rm -rf /"}]}, "pessoal", "ações"),
        ({"actions": [{**NOTICE, "url": "https://example.com"}]}, "pessoal", "ações"),
        ({"trigger": {"type": "situacao", "collector": "disco"}}, "pessoal", "Infraestrutura"),
        ({"actions": [{"type": "relatorio", "report": "servidor"}]}, "empresa", "Infraestrutura"),
        ({"name": "  "}, "pessoal", "nome"),
    ],
)
def test_invalid_definitions_are_refused(changes, slug, message):
    with pytest.raises(Invalid, match=message):
        parse(body(**changes), slug)


def test_every_template_is_valid_and_none_is_created(owner):
    ready = [t for t in TEMPLATES if t["definition"]]
    for template in ready:
        parse(template["definition"], template["context"])
    assert len(ready) == 6 and all(t["blocked"] or t["link"] for t in TEMPLATES if t not in ready)
    activate_scope(owner.pk)
    assert not Automation.objects.exists()


# Execução


def test_disabled_automation_never_runs(owner, clock):
    automation(owner, enabled=False)
    clock.now = at(9)
    tick(owner)
    assert not runs() and not notices()


def test_runs_once_per_schedule(owner, clock):
    routine = automation(owner)
    tick(owner)
    assert not runs()
    clock.now = at(8, 1)
    for _ in range(3):
        tick(owner)
    [run] = runs()
    assert run.status == RunStatus.DONE and run.due_at == at(8)
    [notice] = notices()
    assert notice.title == "Olhar o painel" and notice.delivered_at
    routine.refresh_from_db()
    assert routine.next_run_at == at(8, day=10)
    clock.now = at(8, day=10)
    tick(owner)
    assert len(runs()) == 2


def test_database_refuses_a_second_run_of_the_same_fact(owner, clock):
    automation(owner)
    clock.now = at(8)
    tick(owner)
    [run] = runs()
    run.pk = None
    run._state.adding = True
    with pytest.raises(IntegrityError), transaction.atomic():
        run.save()


def test_late_run_and_missed_runs_do_not_pile_up(owner, clock):
    automation(owner)
    clock.now = at(10, day=11)  # três horários vencidos; o último, há duas horas
    tick(owner)
    [run] = runs()
    assert run.status == RunStatus.DONE and run.due_at == at(8, day=11)
    clock.now = at(20, day=13)  # doze horas de atraso
    tick(owner)
    [missed] = runs(RunStatus.MISSED)
    assert missed.due_at == at(8, day=13) and len(notices()) == 1


def test_condition_controls_the_run(owner, clock):
    late = {"measure": "tarefas-atrasadas", "operator": "minimo", "value": 1}
    automation(owner, conditions=[late])
    clock.now = at(8)
    tick(owner)
    [run] = runs()
    assert run.status == RunStatus.SKIPPED and "Tarefas atrasadas: 0" in run.lines[0]
    assert not notices()
    # Uma tarefa atrasada de outro contexto não conta.
    Task.objects.create(
        owner=owner, context=context(owner, "empresa"), title="X", due_date=at(8, day=1).date()
    )
    clock.now = at(8, day=10)
    tick(owner)
    assert len(runs(RunStatus.SKIPPED)) == 2
    Task.objects.create(
        owner=owner, context=context(owner), title="Y", due_date=at(8, day=1).date()
    )
    clock.now = at(8, day=11)
    tick(owner)
    assert len(runs(RunStatus.DONE)) == 1


def test_failure_undoes_effects_and_retries_with_growing_waits(owner, clock, monkeypatch):
    broken = SimpleNamespace(
        label="Quebrado", build=lambda: (_ for _ in ()).throw(ValueError()), system=False
    )
    automation(owner, NOTICE, {"type": "relatorio", "report": "semana"})
    original = reports.REPORTS["semana"]
    monkeypatch.setitem(reports.REPORTS, "semana", broken)
    clock.now = at(8)
    waits = []
    for _ in range(4):
        tick(owner)
        [run] = runs()
        if run.next_try_at:
            tick(owner)  # antes da hora, nada acontece
            assert Run.objects.get().attempts == run.attempts
            waits.append((run.next_try_at - clock.now).seconds // 60)
            assert not notices()  # o primeiro aviso foi desfeito junto
            clock.now = run.next_try_at
    assert waits == [1, 5, 15]
    [run] = runs()
    assert run.status == RunStatus.FAILED and run.attempts == 4
    assert [n.title for n in notices()] == ["A automação Rotina falhou"]
    assert AuditEvent.objects.filter(action="automacao.falhou").count() == 1

    monkeypatch.setitem(reports.REPORTS, "semana", original)
    clock.now = at(8, day=10)
    tick(owner)
    assert len(runs(RunStatus.DONE)) == 1


def test_one_broken_automation_does_not_stop_the_others(owner, clock, monkeypatch):
    automation(owner, trigger={"type": "compromisso", "minutes": 30})
    automation(owner)
    monkeypatch.setattr(services, "_events", lambda *a: 1 / 0)
    clock.now = at(8)
    tick(owner)
    assert len(runs(RunStatus.DONE)) == 1


def test_general_stop_blocks_and_undoes(owner, clock, monkeypatch):
    automation(owner)
    clock.now = at(8)
    gate.stop(owner.pk)
    tick(owner)
    assert not runs()
    gate.resume(owner.pk)
    # A parada chega depois que a execução começou.
    answers = iter([False, True])
    monkeypatch.setattr(services.gate, "is_stopped", lambda owner_id: next(answers))
    tick(owner)
    [run] = runs()
    assert run.status == RunStatus.CANCELLED and not notices()


def test_pause_cancels_retry_and_resume_counts_from_now(owner, clock, monkeypatch):
    routine = automation(owner)
    monkeypatch.setattr(services, "_perform", lambda *a: 1 / 0)
    clock.now = at(8)
    tick(owner)
    routine.refresh_from_db()
    services.set_enabled(routine, False)
    assert runs()[0].status == RunStatus.CANCELLED and routine.next_run_at is None
    clock.now = at(12, day=12)
    services.set_enabled(routine, True)
    tick(owner)
    assert len(runs()) == 1 and routine.next_run_at == at(8, day=13)


def test_quiet_hours_and_observer_hold_the_notice(owner, clock):
    automation(owner, trigger={**DAILY, "time": "23:00"})
    automation(owner, slug="empresa")
    context(owner, "empresa", autonomy_level=AutonomyLevel.OBSERVER)
    clock.now = at(8)
    tick(owner)
    clock.now = at(23)
    tick(owner)
    assert [n.hold for n in notices()] == [Hold.SUMMARY, Hold.QUIET]


# Gatilhos por evento


def test_reminder_before_confirmed_events(owner, clock):
    automation(owner, trigger={"type": "compromisso", "minutes": 30})
    fields = {"owner": owner, "ends_at": at(12)}
    here, other = context(owner), context(owner, "empresa")
    event = Event.objects.create(context=here, title="Dentista", starts_at=at(9), **fields)
    Event.objects.create(context=here, title="Talvez", starts_at=at(9), confirmed=False, **fields)
    Event.objects.create(context=other, title="Reunião", starts_at=at(9), **fields)
    clock.now = at(8, 29)
    tick(owner)
    assert not runs()
    clock.now = at(8, 31)
    tick(owner)
    tick(owner)
    [notice] = notices()
    assert notice.body == "09:00: Dentista"
    event.starts_at = at(10)  # remarcado: vale um novo lembrete
    event.save()
    clock.now = at(9, 40)
    tick(owner)
    assert [r.cause for r in runs()] == ["09:00: Dentista", "10:00: Dentista"]


def test_situation_runs_once_until_there_is_news(owner, clock):
    where = context(owner, "profissional", autonomy_level=AutonomyLevel.COPILOT)
    Task.objects.create(owner=owner, context=where, title="Migrar painel")
    template = next(t for t in TEMPLATES if t["key"] == "paradas")["definition"]
    automation(owner, *template["actions"], trigger=template["trigger"], slug="profissional")
    clock.now = at(9, day=16)
    engine.collect(owner.pk)
    for _ in range(2):
        tick(owner)
    [run] = runs()
    assert "Migrar painel: última atividade em 09/12/2026, há 7 dias" in str(run.report)
    [request] = ActionRequest.objects.all()
    assert request.tool == CREATE and request.status == Status.PENDING
    # O aviso retido do monitoramento sai, porque a automação já avisou o mesmo.
    assert not Notification.objects.filter(source="tarefas-paradas").exists()

    engine.collect(owner.pk)
    tick(owner)
    assert len(runs()) == 1
    old = timezone.now() - timedelta(days=9)
    another = Task.objects.create(owner=owner, context=where, title="Outra")
    Task.objects.filter(pk=another.pk).update(updated_at=old)
    clock.now = at(9, 5, day=16)
    engine.collect(owner.pk)
    tick(owner)
    assert len(runs()) == 2


# Ações e autonomia


@pytest.mark.parametrize(
    "level, authorized, requests, kind",
    [
        (AutonomyLevel.ASSISTANT, False, [], "sugestao"),
        (AutonomyLevel.COPILOT, False, [Status.PENDING], "aprovacao"),
        (AutonomyLevel.COPILOT, True, [Status.PENDING], "aprovacao"),
        (AutonomyLevel.EXECUTOR, True, [Status.APPROVED], None),
    ],
)
def test_task_follows_the_autonomy_level(owner, clock, queue, level, authorized, requests, kind):
    where = context(owner, autonomy_level=level)
    if authorized:
        ToolAuthorization.objects.create(owner=owner, context=where, tool=CREATE)
    automation(owner, TASK)
    clock.now = at(8)
    tick(owner)
    assert list(ActionRequest.objects.values_list("status", flat=True)) == requests
    assert [n.kind for n in notices()] == ([kind] if kind else [])
    assert not Task.objects.exists()
    for job in queue:
        execute_action(*job)
    activate_scope(owner.pk)
    assert Task.objects.count() == (1 if level == AutonomyLevel.EXECUTOR else 0)


def test_unanswered_request_is_not_repeated(owner, clock):
    context(owner, autonomy_level=AutonomyLevel.COPILOT)
    action = {"type": "tarefa", "title": "Conferir backup"}
    automation(owner, action)
    clock.now = at(8)
    tick(owner)
    clock.now = at(8, day=10)
    tick(owner)
    assert ActionRequest.objects.count() == 1 and len(notices()) == 1
    assert "Já havia um pedido igual" in runs()[1].lines[0]


def test_approved_request_creates_the_task_once(owner, clock, queue):
    context(owner, autonomy_level=AutonomyLevel.COPILOT)
    automation(owner, TASK)
    clock.now = at(8)
    tick(owner)
    request = ActionRequest.objects.get()
    gate.approve(request, request.fingerprint)
    for _ in range(2):
        execute_action(*queue[0])
    activate_scope(owner.pk)
    task = Task.objects.get()
    assert task.title == "Conferir backup" and task.due_date == at(8, day=10).date()


# Isolamento


def test_reports_only_see_their_context(owner, clock):
    for slug in ("pessoal", "empresa"):
        Task.objects.create(owner=owner, context=context(owner, slug), title=f"Tarefa {slug}")
    automation(owner, {"type": "relatorio", "report": "semana"})
    clock.now = at(8)
    tick(owner)
    [run] = runs()
    assert "Tarefa pessoal" in str(run.report) and "empresa" not in str(run.report)
    with data_scope(owner.pk, context(owner, "empresa").pk):
        assert not Automation.objects.exists() and not Run.objects.exists()


def test_other_user_sees_nothing(owner, other_user, clock):
    automation(owner)
    clock.now = at(8)
    services.run_due(other_user.pk)
    activate_scope(other_user.pk)
    assert not Automation.objects.exists()
    activate_scope(owner.pk)
    assert not Run.objects.exists()


def test_week_closing_report(owner):
    where = context(owner)
    Task.objects.create(owner=owner, context=where, title="Feita", done_at=at(6))
    Task.objects.create(owner=owner, context=where, title="Antiga", done_at=at(6, day=4))
    Task.objects.create(owner=owner, context=where, title="Tarde", due_date=at(6, day=8).date())
    with data_scope(owner.pk, where.pk):
        done, _, blocked, _ = reports.week_closing()
    assert done["items"] == ["Feita (concluída em 09/12/2026)"]
    assert blocked["items"] == ["Tarde (prazo 08/12/2026, sem responsável)"]


def test_server_report_works_with_the_restricted_role(owner):
    activate_scope(owner.pk)
    disk, database, _ = reports.server()
    assert "% em uso" in disk["items"][0] and database["items"][0].endswith("MB")


# Simulação, limpeza e API


def test_simulation_changes_nothing(owner):
    where = context(owner, autonomy_level=AutonomyLevel.COPILOT)
    data = body(actions=[NOTICE, TASK, {"type": "relatorio", "report": "semana"}])
    result = services.simulate(where, parse(data, "pessoal"))
    assert result["next"][0] == at(8) and len(result["next"]) == 5
    assert result["would_run"] and len(result["actions"]) == 3
    assert "pedir sua aprovação" in result["actions"][1]["text"]
    for model in (Automation, Run, Notification, ActionRequest, Task):
        assert not model.objects.exists()


def test_old_history_is_removed(owner, clock):
    automation(owner)
    clock.now = at(8)
    tick(owner)
    clock.now = at(8) + timedelta(days=91)
    services.prune(owner.pk)
    activate_scope(owner.pk)
    assert not Run.objects.exists()


def test_api_creates_disabled_and_switches(signed_in, owner, clock):
    path = "/api/v1/contexts/pessoal/automations"
    assert signed_in.send("post", f"{path}/simulate", body()).status_code == 200
    created = signed_in.send("post", path, {**body(), "enabled": True})
    assert created.status_code == 400  # campo fora do formato
    created = signed_in.send("post", path, body()).json()
    assert created["enabled"] is False and created["next"] == []

    one = f"/api/v1/automations/{created['id']}"
    on = signed_in.send("post", f"{one}/switch", {"enabled": True}).json()
    assert on["enabled"] and len(on["next"]) == 3
    changed = body(trigger={**DAILY, "time": "09:00"})
    changed = signed_in.send("put", one, changed).json()
    assert changed["enabled"] and "09:00" in changed["trigger_text"]
    assert signed_in.send("post", f"{one}/switch", {"enabled": False}).json()["next"] == []
    assert len(signed_in.get("/api/v1/automations").json()["automations"]) == 1
    assert signed_in.send("delete", one).status_code == 204
    activate_scope(owner.pk)
    actions = AuditEvent.objects.filter(action__startswith="automacao.").order_by("pk")
    assert sorted(actions.values_list("action", flat=True)) == [
        "automacao.alterada",
        "automacao.criada",
        "automacao.excluida",
        "automacao.ligada",
        "automacao.pausada",
    ]
    assert "Rotina" not in str(list(actions.values("details", "target")))


def test_delete_withdraws_the_pending_request(signed_in, owner, clock):
    context(owner, autonomy_level=AutonomyLevel.COPILOT)
    routine = automation(owner, TASK)
    clock.now = at(8)
    tick(owner)
    # A sessão do teste usa o relógio real; o pedido só precisa existir.
    assert signed_in.send("delete", f"/api/v1/automations/{routine.pk}").status_code == 204
    activate_scope(owner.pk)
    assert ActionRequest.objects.get().status == Status.CANCELLED


# Rascunho por texto


@pytest.fixture
def draft(signed_in, monkeypatch):
    monkeypatch.setattr(tasks.write_draft, "delay", tasks.write_draft)

    def ask(text, slug="pessoal"):
        answer = signed_in.send(
            "post", f"/api/v1/contexts/{slug}/automations/draft", {"text": text}
        )
        assert answer.status_code == 202
        return signed_in.get(f"/api/v1/automations/drafts/{answer.json()['id']}").json()

    return ask


def use_model(owner, key):
    activate_scope(owner.pk)
    AISettings.objects.update_or_create(owner=owner, defaults={"primary_model": key})


def test_draft_needs_ai_allowed_in_the_context(draft, owner):
    use_model(owner, "deepseek:deepseek-flash")
    result = draft("Toda quarta às 9h, me avise do backup")
    assert result["status"] == "falhou" and "bloqueada" in result["error"]


def test_draft_fills_the_editor_and_saves_nothing(draft, owner):
    use_model(owner, "simulado:fluente")
    result = draft("Toda quarta às 9h, me avise do backup")
    assert result["status"] == "pronto", result
    assert result["definition"]["trigger"]["weekdays"] == [2]
    assert "text" not in result
    refused = draft("Mande um WhatsApp para o cliente toda sexta")
    assert "WhatsApp" in refused["error"]
    activate_scope(owner.pk)
    assert not Automation.objects.exists()


def test_old_format_is_paused_and_does_not_break_the_list(signed_in, owner, clock):
    routine = automation(owner)
    Automation.objects.filter(pk=routine.pk).update(actions=[{"type": "extinta"}])
    clock.now = at(8)
    tick(owner)
    routine.refresh_from_db()
    assert not routine.enabled
    with pytest.raises(Invalid):
        of(routine)
    [shown] = signed_in.get("/api/v1/automations").json()["automations"]
    assert "versão anterior" in shown["trigger_text"]
