import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.mcp import simulated

FAULTS = ["fora", "ritmo", "chave", "versao", "perdido", "incerto"]


class Command(BaseCommand):
    help = "Muda os servidores MCP fictícios. Só funciona com DEPHUS_SIMULATED_AI."

    def add_arguments(self, parser):
        actions = ["ver", "token", "links", "mudar", "falhar", "limpar"]
        parser.add_argument("comando", choices=actions)
        parser.add_argument("valor", nargs="?", default="", help="nome da ferramenta ou falha")
        parser.add_argument("--texto", default="Descrição nova.")
        parser.add_argument("--leitura", action="store_true", help="falhar na próxima leitura")

    def handle(self, *args, **options):
        if not settings.AI_SIMULATED:
            raise CommandError("Ligue DEPHUS_SIMULATED_AI para usar os servidores fictícios.")
        value = options["valor"]
        match options["comando"]:
            case "token":
                self.stdout.write(simulated.TOKEN)
            case "links":
                self.stdout.write(f"{simulated.URL}\n{simulated.OLD_URL}")
            case "mudar":
                try:
                    simulated.change(value, description=options["texto"])
                except StopIteration:
                    raise CommandError("Não há ferramenta com este nome.") from None
            case "falhar":
                if value not in FAULTS:
                    raise CommandError(f"Falhas: {', '.join(FAULTS)}.")
                simulated.fail(value, "tools/list" if options["leitura"] else "tools/call")
            case "limpar":
                simulated.reset()
            case "ver":
                self.stdout.write(json.dumps(simulated.load(), ensure_ascii=False, indent=1))
