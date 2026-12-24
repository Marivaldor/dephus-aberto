from celery import shared_task
from django.contrib.auth import get_user_model

from apps.core.db import data_scope
from apps.meetings import reading


@shared_task
def read_transcript(owner_id: str, context_id: str, meeting_id: str) -> None:
    reading.advance(owner_id, context_id, meeting_id)


@shared_task
def sweep() -> None:
    for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
        with data_scope(owner_id):
            reading.sweep()
