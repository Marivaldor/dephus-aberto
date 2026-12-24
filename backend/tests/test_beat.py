"""O agendador vive dentro do worker: se ele parar, o worker não pode seguir como se nada fosse."""

import os

import pytest
from django.conf import settings

from config import beat
from config.celery import app


@pytest.fixture(autouse=True)
def alive(tmp_path, monkeypatch):
    monkeypatch.setattr(beat, "ALIVE", tmp_path / "vivo")
    return tmp_path / "vivo"


def age(path, seconds):
    path.touch()
    moment = path.stat().st_mtime - seconds
    os.utime(path, (moment, moment))


def test_schedule_is_loaded_without_a_file(alive, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    scheduler = beat.Scheduler(app=app, lazy=True)
    scheduler.setup_schedule()
    assert set(settings.CELERY_BEAT_SCHEDULE) <= set(scheduler.schedule)
    monkeypatch.setattr(scheduler, "apply_entry", lambda *args, **kwargs: None)
    assert scheduler.tick() <= 60
    assert not beat.is_stale() and list(tmp_path.iterdir()) == [alive]


def test_celery_uses_this_scheduler():
    assert app.conf.beat_scheduler == "config.beat:Scheduler"


def test_dead_scheduler_stops_the_worker_once(alive):
    age(alive, beat.STALE + 1)
    stops, waits = [], []
    beat._watch(lambda: stops.append(1), waits.append)
    assert stops == [1] and waits == [beat.CHECK] * 2


def test_scheduler_that_comes_back_keeps_the_worker(alive):
    """Volta da suspensão: atrasado na primeira conferência e em dia na seguinte."""
    ages = iter([beat.STALE + 1, 0, 0, beat.STALE + 1, beat.STALE + 1])
    waits = []

    def wait(seconds):
        waits.append(seconds)
        age(alive, next(ages))

    beat._watch(lambda: None, wait)
    assert len(waits) == 5
