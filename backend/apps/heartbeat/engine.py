"""Transforma observações em sinais e decide o que fazer com cada um, sem usar IA."""

import logging
from datetime import timedelta

from django.db import connection, transaction
from django.utils import timezone

from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import data_scope
from apps.heartbeat.collectors import COLLECTORS, Observation
from apps.heartbeat.models import CollectorRule, Decision, HeartbeatRun, Outcome, Signal
from apps.notifications import services as notifications
from apps.notifications.models import Kind
from apps.policy import gate

logger = logging.getLogger(__name__)

NOTIFY_AT, SUMMARY_AT, TRACK_AT = 60, 35, 20
KEEP_RUNS = timedelta(days=7)


def score(seen: Observation, adjustment: int = 0) -> int:
    """De 0 a 100. O retorno do dono sobe ou desce a nota."""
    base = 0.35 * seen.urgency + 0.35 * seen.impact + 0.30 * seen.relevance
    return max(0, min(100, round(base * 20 * seen.confidence / 100) + adjustment))


def decide(seen: Observation, points: int, autonomy: int, alone: bool) -> tuple[Outcome, str]:
    if seen.critical:
        return Outcome.NOTIFY, "Situação crítica: avisa sempre."
    if points < TRACK_AT:
        return Outcome.IGNORE, "Pontuação baixa ou assunto que você pediu para reduzir."
    if points < SUMMARY_AT:
        return Outcome.TRACK, "Pontuação insuficiente para avisar."
    if autonomy == AutonomyLevel.OBSERVER:
        return Outcome.SUMMARY, "Contexto em nível Observador: só entra no resumo."
    if seen.action:
        if autonomy == AutonomyLevel.ASSISTANT:
            return Outcome.SUGGEST, "Contexto em nível Assistente: recomenda, sem preparar a ação."
        if alone:
            return Outcome.ACT, "Ação com autorização permanente neste contexto."
        return Outcome.ASK, "Há uma ação possível, que depende da sua aprovação."
    if points >= NOTIFY_AT:
        return Outcome.NOTIFY, "Pontuação alta."
    return Outcome.SUMMARY, "Relevante, mas pode esperar o resumo."


def _respond(context, signal: Signal, seen: Observation, outcome: Outcome) -> None:
    if outcome <= Outcome.TRACK:
        return
    options = {"kind": Kind.ALERT, "body": seen.detail, "link": seen.link or "/monitoramento"}
    if outcome == Outcome.SUMMARY:
        options["defer"] = True
    elif outcome == Outcome.SUGGEST:
        options |= {"kind": Kind.SUGGESTION, "body": f"Sugestão: {seen.action.summary}."}
    elif outcome in (Outcome.ASK, Outcome.ACT):
        request = gate.propose(
            context,
            seen.action.tool,
            seen.action.arguments,
            summary=seen.action.summary,
            preview=seen.action.preview,
            source=signal.collector,
            reference=signal.pk,
        )
        if request is None:
            return
        options |= {"kind": Kind.APPROVAL, "link": "/aprovacoes", "body": f"{request.summary}?"}
        if outcome == Outcome.ACT:
            options |= {"kind": Kind.INFO, "body": f"{request.summary}.", "defer": True}
    notifications.withdraw(signal.pk)  # o aviso novo substitui o que ainda estava retido
    notifications.notify(
        context,
        title=seen.title,
        source=signal.collector,
        reference=signal.pk,
        critical=seen.critical,
        **options,
    )


def _observe(context, key: str, seen: Observation, signal: Signal | None, points: int) -> None:
    now = timezone.now()
    news = signal is None or seen.level > signal.level or set(seen.items) - set(signal.items)
    if signal is None:
        signal = Signal(
            owner_id=context.owner_id, context=context, collector=key, subject=seen.subject
        )
    else:
        signal.occurrences += 1
    signal.title, signal.detail = seen.title[:200], seen.detail[:1000]
    signal.level, signal.items, signal.last_seen = seen.level, seen.items, now
    if news:
        alone = bool(seen.action) and gate.runs_alone(context, seen.action.tool)
        outcome, reason = decide(seen, points, context.autonomy_level, alone)
        signal.score, signal.outcome = points, outcome
    signal.save()
    if news:
        Decision.objects.create(
            owner_id=context.owner_id,
            context=context,
            signal=signal,
            outcome=outcome,
            score=points,
            reason=reason,
        )
        _respond(context, signal, seen, outcome)


def _resolve(signal: Signal) -> None:
    signal.resolved_at = timezone.now()
    signal.save(update_fields=["resolved_at"])
    notifications.withdraw(signal.pk)
    gate.withdraw(signal.pk)


def _run(collector, context, threshold, adjustment) -> None:
    current = {
        s.subject: s
        for s in Signal.objects.filter(context=context, collector=collector.key, resolved_at=None)
    }
    levels = {subject: s.level for subject, s in current.items()}
    if collector.system:
        observed = list(collector.read(context, threshold, levels))
    else:  # a leitura enxerga só o próprio contexto, também no banco
        with data_scope(context.owner_id, context.pk):
            observed = list(collector.read(context, threshold, levels))
    for seen in observed:
        signal = current.pop(seen.subject, None)
        _observe(context, collector.key, seen, signal, score(seen, adjustment))
    for signal in current.values():
        _resolve(signal)


def _forget(context_id, prefix: str) -> None:
    """Uma origem externa saiu do Dephus: os avisos com os títulos dela saem também. A próxima
    rodada recria o que ainda valer para as outras do contexto."""
    signals = Signal.objects.filter(context=context_id, collector__startswith=prefix)
    notifications.erase([signal.pk for signal in signals])
    signals.delete()


def forget_repository(sender, instance, **kwargs) -> None:
    _forget(instance.context_id, "github-")


def forget_calendar(sender, instance, **kwargs) -> None:
    _forget(instance.context_id, "agenda-")


def rules() -> dict[str, CollectorRule]:
    saved = {rule.collector: rule for rule in CollectorRule.objects.all()}
    return {
        key: saved.get(key) or CollectorRule(collector=key, threshold=c.threshold)
        for key, c in COLLECTORS.items()
    }


def collect(owner_id) -> bool:
    """Uma rodada completa. Devolve False se houver parada geral ou outra rodada em curso."""
    with data_scope(owner_id):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))",
                [f"heartbeat:{owner_id}"],
            )
            if not cursor.fetchone()[0] or gate.is_stopped(owner_id):
                return False
        contexts = list(Context.objects.filter(owner_id=owner_id))
        failures = []
        for key, rule in rules().items():
            collector = COLLECTORS[key]
            if not rule.enabled:
                for signal in Signal.objects.filter(collector=key, resolved_at=None):
                    _resolve(signal)
                continue
            adjustment = notifications.adjustment(key)
            targets = [c for c in contexts if not collector.system or c.slug == "infraestrutura"]
            try:
                with transaction.atomic():
                    for context in targets:
                        _run(collector, context, rule.threshold, adjustment)
            except Exception:
                # Uma leitura que falhou não encerra os sinais nem derruba as demais.
                logger.exception("Falha no coletor %s", key)
                failures.append(key)
        HeartbeatRun.objects.create(owner_id=owner_id, failures=failures)
        HeartbeatRun.objects.filter(created_at__lt=timezone.now() - KEEP_RUNS).delete()
    return True


def tick(owner_id) -> None:
    with data_scope(owner_id):
        if not gate.is_stopped(owner_id):
            notifications.deliver_due()
        gate.sweep()
