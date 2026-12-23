import os

from celery import Celery
from celery.signals import worker_init

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("dephus")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()


@worker_init.connect
def _load_clients(**kwargs):
    """Carregar antes de criar os processos filhos faz com que eles compartilhem a memória."""
    import apps.ai.clients  # noqa: F401
