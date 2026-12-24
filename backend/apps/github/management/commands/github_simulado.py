import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.github import simulated

FAULTS = ["fora", "ritmo", "chave", "perdido", "incerto"]


class Command(BaseCommand):
    help = "Muda o GitHub fictício. Só funciona com DEPHUS_SIMULATED_AI."

    def add_arguments(self, parser):
        actions = ["ver", "issue", "fechar", "testes", "falhar", "limpar"]
        parser.add_argument("comando", choices=actions)
        parser.add_argument("valor", nargs="?", default="")
        parser.add_argument("--escrita", action="store_true", help="falhar na próxima escrita")

    def handle(self, *args, **options):
        if not settings.AI_SIMULATED:
            raise CommandError("Ligue DEPHUS_SIMULATED_AI para usar o GitHub fictício.")
        value = options["valor"]
        match options["comando"]:
            case "issue":
                self.stdout.write(str(simulated.add_issue(value or "Issue de teste")))
            case "fechar":
                simulated.close(int(value))
            case "testes":  # success, failure ou vazio para "em andamento"
                simulated.add_run(value)
            case "falhar":
                if value not in FAULTS:
                    raise CommandError(f"Falhas: {', '.join(FAULTS)}.")
                simulated.fail(value, "POST" if options["escrita"] else "GET")
            case "limpar":
                simulated.reset()
            case "ver":
                self.stdout.write(json.dumps(simulated.load(), ensure_ascii=False, indent=1))
