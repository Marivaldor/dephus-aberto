from celery import shared_task
from django.contrib.auth import get_user_model

from apps.push import sender


@shared_task
def tick() -> None:
    for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
        sender.run(owner_id)


@shared_task
def run(owner_id: str) -> None:
    """Pedida pela tela, para o teste não esperar o minuto seguinte."""
    sender.run(owner_id)
