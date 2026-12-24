from celery import shared_task
from django.contrib.auth import get_user_model

from apps.automations import drafts, services


@shared_task
def tick() -> None:
    for owner_id in get_user_model().objects.filter(is_active=True).values_list("pk", flat=True):
        services.run_due(owner_id)
        services.prune(owner_id)


@shared_task
def write_draft(owner_id: str, context_id: str, draft_id: str) -> None:
    drafts.write(owner_id, context_id, draft_id)
