from celery import shared_task

from apps.policy import gate


@shared_task
def execute_action(owner_id: str, context_id: str, request_id: str) -> None:
    gate.execute(owner_id, context_id, request_id)
