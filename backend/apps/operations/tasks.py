from celery import shared_task
from celery.signals import worker_ready

from apps.operations import services


@shared_task
def pulse() -> None:
    """Mostra na central que o worker está atendendo a fila."""
    services.pulse()


@worker_ready.connect
def _first_signal(**kwargs) -> None:
    """Sem isto, a central acusaria falha até o primeiro sinal periódico."""
    services.pulse()
