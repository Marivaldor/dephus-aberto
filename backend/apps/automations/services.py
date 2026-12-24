"""Dispara, executa e simula automações. Nenhuma ação daqui sai do banco do Dephus."""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from apps.agenda.models import visible
from apps.audit.services import record
from apps.automations import actions, schedule
from apps.automations.definition import Definition, Invalid, Schedule, Situation, Upcoming, of
from apps.automations.measures import MEASURES
from apps.automations.models import Automation, Run, RunStatus
from apps.core.db import data_scope
from apps.heartbeat.models import Signal
from apps.notifications import services as notifications
from apps.notifications.models import Kind
from apps.policy import gate

logger = logging.getLogger(__name__)

LATE_LIMIT = timedelta(hours=6)  # depois disso, a execução atrasada é registrada como perdida
WAITS = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15)]
KEEP = timedelta(days=90)


class _Stopped(Exception):
    pass


@dataclass(frozen=True)
class Occurrence:
    key: str
    due_at: datetime
    cause: str = ""
    signal_id: object = None


def log(action: str, automation: Automation, http=None, **details) -> None:
    """O nome da automação pode ter dado pessoal: a auditoria guarda só o identificador."""
    record(
        action,
        request=http,
        user_id=automation.owner_id,
        context_id=automation.context_id,
        target=str(automation.pk),
        details=details,
    )


# Gatilhos


def _scheduled(automation: Automation, trigger: Schedule, now: datetime) -> list[Occurrence]:
    """Devolve só o último horário vencido. Os anteriores não se acumulam."""
    if automation.next_run_at is None or automation.next_run_at > now:
        return []
    due = max(automation.next_run_at, schedule.last_until(trigger, now))
    automation.next_run_at = schedule.next_after(trigger, now)
    automation.save(update_fields=["next_run_at"])
    return [Occurrence(f"horario:{due.isoformat()}", due)]


def _situations(automation: Automation, trigger: Situation) -> list[Occurrence]:
    """Cada decisão do monitoramento marca uma novidade: a situação surgiu, piorou ou cresceu."""
    found = []
    for signal in Signal.objects.filter(
        context_id=automation.context_id, collector=trigger.collector, resolved_at=None
    ):
        if latest := signal.decisions.first():
            cause = f"{signal.title}. {signal.detail}"[:300]
            found.append(Occurrence(f"situacao:{latest.pk}", latest.created_at, cause, signal.pk))
    return found


def _next_events(context_id, now: datetime):
    # Um dia inteiro começa à meia-noite: "30 minutos antes" não serviria de lembrete.
    found = visible().filter(context_id=context_id, confirmed=True, all_day=False)
    return found.filter(starts_at__gt=now)


def _events(automation: Automation, trigger: Upcoming, now: datetime) -> list[Occurrence]:
    ahead = timedelta(minutes=trigger.minutes)
    return [
        Occurrence(
            f"compromisso:{e.pk}:{e.starts_at.isoformat()}",
            e.starts_at - ahead,
            ", ".join(
                filter(None, [f"{timezone.localtime(e.starts_at):%H:%M}: {e.title}", e.location])
            )[:300],
        )
        for e in _next_events(automation.context_id, now).filter(starts_at__lte=now + ahead)
    ]


def _occurrences(automation: Automation, definition: Definition, now) -> list[Occurrence]:
    trigger = definition.trigger
    if isinstance(trigger, Schedule):
        found = _scheduled(automation, trigger, now)
    elif isinstance(trigger, Situation):
        found = _situations(automation, trigger)
    else:
        found = _events(automation, trigger, now)
    known = automation.runs.filter(key__in=[o.key for o in found]).values_list("key", flat=True)
    return [o for o in found if o.key not in set(known)]


# Execução


def _measure(automation: Automation, definition: Definition) -> list[tuple]:
    with data_scope(automation.owner_id, automation.context_id):
        return [(c, MEASURES[c.measure][1]()) for c in definition.conditions]


def _plans(automation: Automation, definition: Definition, cause="") -> list[actions.Plan]:
    """A leitura enxerga só o contexto da automação, também no banco."""
    with data_scope(automation.owner_id, automation.context_id):
        return [
            actions.plan(automation.context, definition.name, action, cause)
            for action in definition.actions
        ]


def _condition_text(condition, current: int) -> str:
    limit = "no mínimo" if condition.operator == "minimo" else "no máximo"
    return f"{MEASURES[condition.measure][0]}: {current}, e a condição pede {limit} " + str(
        condition.value
    )


def _perform(automation: Automation, definition: Definition, run: Run) -> None:
    failed = [(c, now) for c, now in _measure(automation, definition) if not c.holds(now)]
    if failed:
        run.status = RunStatus.SKIPPED
        run.lines = [_condition_text(c, now) + "." for c, now in failed]
        return
    run.status = RunStatus.DONE
    run.lines = [plan.apply(run) for plan in _plans(automation, definition, run.cause)]


def _execute(automation: Automation, definition: Definition, run: Run, signal_id=None) -> None:
    """Efeitos e registro são confirmados juntos. Uma queda no meio desfaz os dois."""
    run.finished_at, run.next_try_at = timezone.now(), None
    try:
        with transaction.atomic():
            _perform(automation, definition, run)
            if signal_id and run.status == RunStatus.DONE:
                notifications.withdraw(signal_id)  # o monitoramento avisaria a mesma coisa
            if gate.is_stopped(automation.owner_id):  # parada durante a execução: desfaz
                raise _Stopped
    except _Stopped:
        run.status, run.lines, run.report = (
            RunStatus.CANCELLED,
            ["Desfeita pela parada geral."],
            [],
        )
    except Exception:
        logger.exception("Falha na automação %s", automation.pk)
        run.report = []
        if run.attempts <= len(WAITS):
            wait = WAITS[run.attempts - 1]
            run.status, run.next_try_at = RunStatus.RETRY, run.finished_at + wait
            run.lines = ["Erro interno. Nada foi alterado."]
        else:
            run.status = RunStatus.FAILED
            run.lines = [f"Erro interno em {run.attempts} tentativas. Nada foi alterado."]
            log("automacao.falhou", automation, execucao=str(run.pk))
            _warn(automation, run)
    run.save()


def _warn(automation: Automation, run: Run) -> None:
    notifications.notify(
        automation.context,
        kind=Kind.ALERT,
        title=f"A automação {automation.name} falhou",
        body=run.lines[0],
        link=f"/automacoes?execucao={run.pk}",
        source=actions.SOURCE,
        reference=run.pk,
    )


def _new_run(automation: Automation, occurrence: Occurrence) -> Run:
    return Run(
        owner_id=automation.owner_id,
        context_id=automation.context_id,
        automation=automation,
        key=occurrence.key,
        cause=occurrence.cause,
        due_at=occurrence.due_at,
    )


def _advance(automation: Automation) -> None:
    now = timezone.now()
    try:
        definition = of(automation)
    except Invalid:  # um relatório ou uma situação deixou de existir em uma versão nova
        logger.exception("Automação %s com formato antigo foi pausada", automation.pk)
        set_enabled(automation, False)
        return
    for run in automation.runs.filter(status=RunStatus.RETRY, next_try_at__lte=now):
        run.attempts += 1
        _execute(automation, definition, run)
    for occurrence in _occurrences(automation, definition, now):
        run = _new_run(automation, occurrence)
        late = now - occurrence.due_at
        if isinstance(definition.trigger, Schedule) and late > LATE_LIMIT:
            run.status, run.finished_at = RunStatus.MISSED, now
            run.lines = ["O Dephus estava parado neste horário, e o atraso passou de 6 horas."]
            run.save()
            continue
        _execute(automation, definition, run, occurrence.signal_id)


def run_due(owner_id) -> None:
    """Uma transação por automação. A trava impede dois processos na mesma automação, e a chave
    única por fato impede repetir uma execução já registrada."""
    with data_scope(owner_id):
        ids = list(Automation.objects.filter(enabled=True).values_list("pk", flat=True))
    for pk in ids:
        try:
            _turn(owner_id, pk)
        except Exception:  # uma automação com problema não segura as demais
            logger.exception("Falha ao verificar a automação %s", pk)


def _turn(owner_id, pk) -> None:
    with data_scope(owner_id):
        automation = (
            Automation.objects.select_for_update(skip_locked=True, of=["self"])
            .select_related("context")
            .filter(pk=pk, enabled=True)
            .first()
        )
        if automation and not gate.is_stopped(owner_id):
            _advance(automation)


def prune(owner_id) -> None:
    """Apaga o histórico antigo, menos o das situações que continuam em aberto."""
    with data_scope(owner_id):
        open_keys = [
            f"situacao:{pk}"
            for pk in Signal.objects.filter(resolved_at=None).values_list("decisions", flat=True)
        ]
        old = Run.objects.filter(finished_at__lt=timezone.now() - KEEP)
        old.exclude(key__in=open_keys).delete()


# Controle do dono


def set_enabled(automation: Automation, enabled: bool) -> None:
    """Ligar conta os horários a partir de agora. Pausar também desiste de novas tentativas."""
    automation.enabled = enabled
    trigger = of(automation).trigger if enabled else None
    scheduled = isinstance(trigger, Schedule)
    automation.next_run_at = schedule.next_after(trigger, timezone.now()) if scheduled else None
    automation.save()
    if not enabled:
        cancel_retries(automation.runs.all(), "Cancelada porque a automação foi pausada.")


def cancel_retries(runs, reason: str) -> int:
    waiting = runs.filter(status=RunStatus.RETRY)
    return waiting.update(status=RunStatus.CANCELLED, next_try_at=None, lines=[reason])


def withdraw(automation: Automation) -> None:
    """Pedidos e avisos que ainda não chegaram ao dono perdem o sentido com a exclusão."""
    for pk in automation.runs.values_list("pk", flat=True):
        notifications.withdraw(pk)
        gate.withdraw(pk)


# Simulação


def simulate(context, definition: Definition) -> dict:
    """Mostra o que aconteceria agora. Não grava, não avisa e não prepara pedidos."""
    draft = Automation(owner_id=context.owner_id, context=context, name=definition.name)
    now, trigger = timezone.now(), definition.trigger
    checks = _measure(draft, definition)
    upcoming, situations = [], []
    if isinstance(trigger, Schedule):
        upcoming = schedule.upcoming(trigger, now)
    elif isinstance(trigger, Situation):
        situations = [o.cause for o in _situations(draft, trigger)]
    else:
        ahead = timedelta(minutes=trigger.minutes)
        upcoming = [max(now, e.starts_at - ahead) for e in _next_events(context.pk, now)[:5]]
    hold = notifications.hold_now(context.owner_id)
    return {
        "trigger": trigger.describe(),
        "next": upcoming,
        "situations": situations,
        "conditions": [
            {"text": _condition_text(c, current), "ok": c.holds(current)} for c, current in checks
        ],
        "would_run": all(c.holds(current) for c, current in checks),
        "actions": [
            {"text": plan.text, "report": plan.report} for plan in _plans(draft, definition)
        ],
        "hold": str(hold.label) if hold else "",
    }
