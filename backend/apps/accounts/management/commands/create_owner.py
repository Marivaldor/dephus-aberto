from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.audit.services import record
from apps.contexts.services import create_default_contexts


class Command(BaseCommand):
    help = "Cria a conta do dono e os contextos iniciais. A senha é pedida no terminal."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--name", default="")

    @transaction.atomic
    def handle(self, email, name, **options):
        User = get_user_model()
        if User.objects.exists():
            raise CommandError("O dono já foi criado. O Dephus atende um único usuário.")
        password = getpass("Senha (mínimo de 14 caracteres): ")
        if password != getpass("Repita a senha: "):
            raise CommandError("As senhas não conferem.")
        try:
            validate_password(password, User(email=email, first_name=name))
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        user = User.objects.create_user(email, password, first_name=name)
        create_default_contexts(user)
        record("conta.criada", user_id=user.pk)
        self.stdout.write(self.style.SUCCESS("Conta criada. Entre e configure o segundo fator."))
