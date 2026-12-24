import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.notion import simulated

FAULTS = ["fora", "ritmo", "chave", "ocupado", "negado", "perdido", "incerto"]


class Command(BaseCommand):
    help = "Muda o Notion fictício. Só funciona com DEPHUS_SIMULATED_AI."

    def add_arguments(self, parser):
        actions = ["ver", "token", "links", "criar", "mudar", "apagar", "falhar", "limpar"]
        parser.add_argument("comando", choices=actions)
        parser.add_argument("valor", nargs="?", default="", help="título da página ou falha")
        parser.add_argument("--texto", default="Texto de teste.")
        parser.add_argument("--escrita", action="store_true", help="falhar na próxima escrita")

    def handle(self, *args, **options):
        if not settings.AI_SIMULATED:
            raise CommandError("Ligue DEPHUS_SIMULATED_AI para usar o Notion fictício.")
        value = options["valor"]
        match options["comando"]:
            case "token":
                self.stdout.write(simulated.TOKEN)
            case "links":
                for key in (simulated.HOME, simulated.OTHER):
                    title = simulated.load()["nodes"][key]["title"]
                    self.stdout.write(simulated.link(key, title))
            case "criar":
                simulated.add(value or "Página de teste", options["texto"])
            case "mudar" | "apagar":
                try:
                    key = simulated.find(value)
                except StopIteration:
                    raise CommandError("Não há página com este título.") from None
                if options["comando"] == "apagar":
                    simulated.trash(key)
                else:
                    simulated.change(key, body=options["texto"])
            case "falhar":
                if value not in FAULTS:
                    raise CommandError(f"Falhas: {', '.join(FAULTS)}.")
                simulated.fail(value, "ESCRITA" if options["escrita"] else "LEITURA")
            case "limpar":
                simulated.reset()
            case "ver":
                self.stdout.write(json.dumps(simulated.load(), ensure_ascii=False, indent=1))
