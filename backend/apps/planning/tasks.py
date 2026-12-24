from celery import shared_task

from apps.planning import drafts


@shared_task
def write_draft(owner_id: str, context_id: str, draft_id: str) -> None:
    drafts.write(owner_id, context_id, draft_id)
