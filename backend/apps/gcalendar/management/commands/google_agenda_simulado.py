import json
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.gcalendar import simulated

FAULTS = ["fora", "ritmo", "chave", "desligada", "perdido", "incerto"]


class Command(BaseCommand):
    help = "Muda o Google Agenda fictício. Só funciona com DEPHUS_SIMULATED_AI."

    def add_arguments(self, parser):
        actions = ["ver", "chave", "criar", "cancelar", "falhar", "limpar"]
        parser.add_argument("comando", choices=actions)
        parser.add_argument("valor", nargs="?", default="")
        parser.add_argument("--dias", type=int, default=1, help="daqui a quantos dias")
        parser.add_argument("--hora", type=int, default=15)
        parser.add_argument("--escrita", action="store_true", help="falhar na próxima escrita")

    def handle(self, *args, **options):
        if not settings.AI_SIMULATED:
            raise CommandError("Ligue DEPHUS_SIMULATED_AI para usar o Google Agenda fictício.")
        value = options["valor"]
        match options["comando"]:
            case "chave":
                self.stdout.write(simulated.key_file())
            case "criar":
                start = simulated.at(options["dias"], options["hora"])
                title = value or "Compromisso de teste"
                self.stdout.write(simulated.add(title, start, start + timedelta(hours=1)))
            case "cancelar":
                simulated.cancel(value)
            case "falhar":
                if value not in FAULTS:
                    raise CommandError(f"Falhas: {', '.join(FAULTS)}.")
                simulated.fail(value, "POST" if options["escrita"] else "GET")
            case "limpar":
                simulated.reset()
            case "ver":
                self.stdout.write(json.dumps(simulated.load(), ensure_ascii=False, indent=1))
