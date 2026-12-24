from celery import shared_task
from django.contrib.auth import get_user_model

from apps.briefing.services import run_scheduled


@shared_task
def daily() -> None:
    for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
        run_scheduled(owner_id)
