from django.apps import AppConfig


class HeartbeatConfig(AppConfig):
    name = "apps.heartbeat"

    def ready(self):
        from django.db.models.signals import post_delete

        from apps.github.models import Repository
        from apps.heartbeat.engine import forget_repository

        post_delete.connect(forget_repository, sender=Repository, dispatch_uid="sinais-github")
