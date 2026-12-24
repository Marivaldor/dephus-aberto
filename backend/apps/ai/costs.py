"""Tetos de gasto. A reserva acontece antes da chamada, sob trava, e nunca passa do limite."""

from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.db.models import Sum
from django.utils import timezone

from apps.ai.catalog import Model
from apps.ai.errors import AIError
from apps.ai.models import AISettings, Budget, UsageRecord, UsageStatus
from apps.core.db import data_scope

ZERO = Decimal(0)
NO_BALANCE = "http_402"
PLAN_LIMIT = "subscription_sharing_usage_limit_exceeded"


def month_start():
    return timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_usage(**filters):
    return UsageRecord.objects.filter(created_at__gte=month_start(), **filters)


def spent(**filters) -> Decimal:
    return month_usage(**filters).aggregate(total=Sum("cost_usd"))["total"] or ZERO


def get_settings(owner_id) -> AISettings:
    return AISettings.objects.filter(owner_id=owner_id).first() or AISettings(owner_id=owner_id)


def total(reference) -> Decimal:
    """Tudo o que um trabalho já gastou ou reservou, sem limite de mês."""
    rows = UsageRecord.objects.filter(reference=reference)
    return rows.aggregate(total=Sum("cost_usd"))["total"] or ZERO


def reserve(
    owner_id,
    context_id,
    agent,
    task,
    model: Model,
    tokens_in,
    tokens_out,
    reference,
    job_limit: Decimal | None = None,
):
    """Reserva o custo máximo possível da chamada ou recusa com `budget_exceeded`.

    `job_limit` é o orçamento próprio do trabalho identificado por `reference`."""
    estimate = model.cost(tokens_in, 0, tokens_out)
    with data_scope(owner_id):
        with connection.cursor() as cursor:
            # Uma reserva por vez: duas chamadas simultâneas não passam juntas pelo teto.
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"ai:{owner_id}"]
            )
        limits = [("o teto mensal de IA", get_settings(owner_id).monthly_limit_usd, {})]
        for budget in Budget.objects.filter(agent=agent, task__in=["", task]):
            scope = {"agent": agent, **({"task": task} if budget.task else {})}
            name = f"o teto de {agent}" + (f" para {task}" if budget.task else "")
            limits.append((name, budget.monthly_limit_usd, scope))
        for name, limit, scope in limits:
            if spent(**scope) + estimate > limit:
                raise AIError(
                    "budget_exceeded",
                    f"A chamada passaria {name} (US$ {limit:.2f}). Nada foi enviado ao provedor.",
                )
        if job_limit is not None and total(reference) + estimate > job_limit:
            raise AIError(
                "budget_exceeded",
                f"A próxima chamada passaria o orçamento deste trabalho (US$ {job_limit:.2f}).",
            )
        return UsageRecord.objects.create(
            owner_id=owner_id,
            context_id=context_id,
            agent=agent,
            task=task,
            reference=reference,
            model=model.key,
            status=UsageStatus.RESERVED,
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            cost_usd=estimate,
        ).pk


def settle(owner_id, usage_id, model: Model, tokens_in, cached, tokens_out, reported) -> Decimal:
    cost = model.cost(tokens_in, cached, tokens_out)
    with data_scope(owner_id):
        UsageRecord.objects.filter(pk=usage_id).update(
            status=UsageStatus.REPORTED if reported else UsageStatus.ESTIMATED,
            input_tokens=tokens_in,
            cached_tokens=cached,
            output_tokens=tokens_out,
            cost_usd=cost,
        )
    return cost


def mark_failure(owner_id, usage_id, reason: str) -> None:
    with data_scope(owner_id):
        UsageRecord.objects.filter(pk=usage_id).update(failure=reason)


def exhausted() -> dict[str, str]:
    """Provedores cuja última chamada falhou por falta de saldo ou de franquia."""
    last: dict[str, str] = {}
    since = timezone.now() - timedelta(days=30)
    rows = UsageRecord.objects.filter(created_at__gte=since).exclude(status=UsageStatus.RESERVED)
    for model, failure in rows.order_by("created_at").values_list("model", "failure"):
        last[model.partition(":")[0]] = failure
    return {name: why for name, why in last.items() if why in (NO_BALANCE, PLAN_LIMIT)}
