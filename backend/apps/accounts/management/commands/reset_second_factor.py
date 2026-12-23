from allauth.mfa.models import Authenticator
from allauth.usersessions.models import UserSession
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.audit.services import record


class Command(BaseCommand):
    help = "Remove o segundo fator e encerra as sessões. O próximo login pede novo cadastro."

    def add_arguments(self, parser):
        parser.add_argument("email")

    @transaction.atomic
    def handle(self, email, **options):
        user = get_user_model().objects.filter(email=email.lower()).first()
        if user is None:
            raise CommandError("Conta não encontrada.")
        Authenticator.objects.filter(user=user).delete()
        for session in UserSession.objects.filter(user=user):
            session.end()
        record("segundo_fator.removido", user_id=user.pk, details={"origem": "terminal"})
        self.stdout.write(self.style.SUCCESS("Segundo fator removido e sessões encerradas."))
