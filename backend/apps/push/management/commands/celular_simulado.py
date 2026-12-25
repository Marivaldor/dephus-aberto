import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.push import simulated


class Command(BaseCommand):
    help = "Mostra o que chegou ao Firebase fictício. Só funciona com DEPHUS_SIMULATED_AI."

    def add_arguments(self, parser):
        parser.add_argument("comando", choices=["ver", "chave", "aplicativo"])

    def handle(self, *args, **options):
        if not settings.AI_SIMULATED:
            raise CommandError("Ligue DEPHUS_SIMULATED_AI para usar o Firebase fictício.")
        match options["comando"]:
            case "chave":
                self.stdout.write(simulated.key_file())
            case "aplicativo":
                self.stdout.write(simulated.app_file())
            case "ver":
                self.stdout.write(json.dumps(simulated.sent(), ensure_ascii=False, indent=1))
