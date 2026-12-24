from celery import shared_task
from django.contrib.auth import get_user_model

from apps.core.db import data_scope
from apps.research import services


@shared_task
def advance_research(owner_id: str, context_id: str, research_id: str) -> None:
    services.advance(owner_id, context_id, research_id)


@shared_task
def sweep() -> None:
    for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
        with data_scope(owner_id):
            services.sweep()
