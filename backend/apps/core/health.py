import logging

from django.core.cache import cache
from django.http import JsonResponse

from apps.core.db import isolation_problems

logger = logging.getLogger(__name__)


def healthz(request):
    return JsonResponse({"status": "ok"})


def readyz(request):
    """Pronto somente com banco, Redis e isolamento por linha funcionando."""
    checks = {}
    try:
        problems = isolation_problems()
        checks["database"] = "ok"
        checks["isolation"] = "falha" if problems else "ok"
        for problem in problems:
            logger.error(problem)
    except Exception:
        logger.exception("Banco indisponível")
        checks["database"] = "falha"
    try:
        cache.set("readyz", "1", 5)
        checks["redis"] = "ok"
    except Exception:
        logger.exception("Redis indisponível")
        checks["redis"] = "falha"
    ready = all(value == "ok" for value in checks.values())
    return JsonResponse(
        {"status": "ok" if ready else "falha", **checks}, status=200 if ready else 503
    )
