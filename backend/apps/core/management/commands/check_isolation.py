from django.core.management.base import BaseCommand, CommandError

from apps.core.db import isolation_problems


class Command(BaseCommand):
    help = "Verifica se o PostgreSQL impõe o isolamento por linha para o papel atual."

    def handle(self, *args, **options):
        problems = isolation_problems()
        if problems:
            raise CommandError("\n".join(problems))
        self.stdout.write(self.style.SUCCESS("Isolamento por linha ativo."))
