"""Agendador dentro do worker. Se ele morrer, o worker encerra e o Docker sobe os dois de novo.

A agenda padrão do Celery fica em um arquivo, e uma falha nele derruba só o agendador: o worker
continua atendendo e nada periódico acontece. Aqui ela fica na memória, porque /tmp já não
sobrevivia a uma troca do serviço.
"""

import logging
import os
import signal
import threading
import time
from pathlib import Path

from celery import beat

logger = logging.getLogger(__name__)

ALIVE = Path("/tmp/dephus-agendador")  # noqa: S108
STALE = 180  # segundos. Há tarefas a cada 60, então o arquivo é tocado pelo menos nesse ritmo
CHECK = 60


class Scheduler(beat.Scheduler):
    max_interval = 60

    def setup_schedule(self):
        self.merge_inplace(self.app.conf.beat_schedule)
        self.install_default_entries(self.schedule)

    def tick(self, *args, **kwargs):
        ALIVE.touch()
        return super().tick(*args, **kwargs)


def is_stale() -> bool:
    try:
        return time.time() - ALIVE.stat().st_mtime > STALE
    except FileNotFoundError:
        return True


def _watch(stop, wait) -> None:
    missed = 0
    while missed < 2:  # duas vezes seguidas: o computador pode só ter voltado da suspensão
        wait(CHECK)
        missed = missed + 1 if is_stale() else 0
    logger.critical("O agendador parou. O worker será reiniciado.")
    stop()


def watch() -> None:
    def stop():
        os.kill(os.getpid(), signal.SIGTERM)  # termina o que está em andamento antes de sair

    ALIVE.touch()
    threading.Thread(target=_watch, args=(stop, time.sleep), daemon=True).start()
