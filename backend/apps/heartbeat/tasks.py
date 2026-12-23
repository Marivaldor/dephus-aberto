from celery import shared_task
from django.contrib.auth import get_user_model

from apps.heartbeat import engine


def _owners():
    return list(get_user_model().objects.filter(is_active=True).values_list("pk", flat=True))


@shared_task
def tick() -> None:
    for owner_id in _owners():
        engine.tick(owner_id)


@shared_task
def collect(owner_id: str | None = None) -> None:
    for owner in [owner_id] if owner_id else _owners():
        engine.collect(owner)
