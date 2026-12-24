from django.apps import AppConfig


class BriefingConfig(AppConfig):
    name = "apps.briefing"

    def ready(self):
        from django.db.models.signals import post_delete

        from apps.agenda.models import Calendar
        from apps.briefing.services import forget_calendar, forget_repository
        from apps.github.models import Repository

        post_delete.connect(forget_repository, sender=Repository, dispatch_uid="resumo-github")
        post_delete.connect(forget_calendar, sender=Calendar, dispatch_uid="resumo-agenda")
