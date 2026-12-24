import logging
import signal
import tempfile
import time
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import connection

from apps.core.db import data_scope
from apps.telegram.poller import cycle
from apps.telegram.services import prune

logger = logging.getLogger(__name__)
SIGNAL = Path(tempfile.gettempdir(), "sinal")  # lido pela verificação de saúde do contêiner


class Command(BaseCommand):
    help = "Lê e envia mensagens do Telegram até ser interrompido. Rode uma só instância."

    def handle(self, *args, **options):
        self.running, last_prune = True, 0.0
        signal.signal(signal.SIGTERM, self._stop)
        signal.signal(signal.SIGINT, self._stop)
        while self.running:
            worked = False
            try:
                owners = get_user_model().objects.filter(is_active=True)
                for owner_id in list(owners.values_list("pk", flat=True)):
                    worked = cycle(owner_id) or worked
                    if time.monotonic() - last_prune > 3600:
                        with data_scope(owner_id):
                            prune(owner_id)
                if time.monotonic() - last_prune > 3600:
                    last_prune = time.monotonic()
                SIGNAL.touch()
            except Exception:
                logger.exception("Falha na leitura do Telegram")
                connection.close()  # o banco pode ter reiniciado
                time.sleep(5)
            if not worked and self.running:
                time.sleep(3)

    def _stop(self, *args):
        self.running = False
