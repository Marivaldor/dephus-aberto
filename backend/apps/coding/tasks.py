from celery import shared_task
from django.contrib.auth import get_user_model

from apps.coding import work
from apps.core.db import data_scope


@shared_task
def advance_fix(owner_id: str, context_id: str, fix_id: str) -> None:
    work.advance(owner_id, context_id, fix_id)


@shared_task
def sweep() -> None:
    for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
        with data_scope(owner_id):
            work.sweep()
