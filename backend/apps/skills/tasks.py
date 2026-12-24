import logging
from datetime import timedelta

from celery import shared_task
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.core.db import data_scope
from apps.policy.gate import is_stopped
from apps.skills import runner, services
from apps.skills.models import SkillVersion, Status

logger = logging.getLogger(__name__)

RETRY_AFTER = timedelta(minutes=2)
GIVE_UP = timedelta(minutes=30)


@shared_task
def test_version(owner_id: str, context_id: str, version_id: str) -> None:
    """Pode repetir sem efeito: os testes só usam os dados escritos neles."""
    with data_scope(owner_id, context_id):
        waiting = SkillVersion.objects.filter(pk=version_id, status=Status.TESTING)
        version = None if is_stopped(owner_id) else waiting.first()
    if version is None:
        return
    try:
        status, report = services.run_tests(version)
    except runner.Unavailable as exc:
        logger.warning("Executor indisponível: %s", exc)
        return  # a varredura tenta de novo
    except services.Invalid as exc:
        status, report = Status.REJECTED, [{"name": "SKILL.md", "ok": False, "detail": str(exc)}]
    with data_scope(owner_id, context_id):
        waiting.filter(queued_at=version.queued_at).update(status=status, report=report)


@shared_task
def sweep() -> None:
    """Retoma testes que ficaram para trás por queda do worker ou do executor."""
    now = timezone.now()
    for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
        with data_scope(owner_id):
            if is_stopped(owner_id):
                continue
            stuck = SkillVersion.objects.filter(
                status=Status.TESTING, queued_at__lt=now - RETRY_AFTER
            )
            detail = "O executor não respondeu. Peça para testar de novo."
            stuck.filter(queued_at__lt=now - GIVE_UP).update(
                status=Status.REJECTED, report=[{"name": "Executor", "ok": False, "detail": detail}]
            )
            waiting = list(stuck.values_list("context_id", "pk"))
        for context_id, pk in waiting:
            test_version.delay(str(owner_id), str(context_id), str(pk))
