from celery import shared_task
from django.contrib.auth import get_user_model

from apps.mcp import sync


@shared_task
def tick() -> None:
    for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
        sync.run(owner_id)


@shared_task
def run(owner_id: str) -> None:
    """Pedida pela tela ou por uma aprovação, para não esperar o minuto seguinte."""
    sync.run(owner_id)
