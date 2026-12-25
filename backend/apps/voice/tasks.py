from celery import shared_task
from django.contrib.auth import get_user_model

from apps.core.db import data_scope
from apps.voice.services import expire


@shared_task
def sweep() -> None:
    for owner_id in get_user_model().objects.values_list("pk", flat=True):
        with data_scope(owner_id):
            expire(owner_id)
