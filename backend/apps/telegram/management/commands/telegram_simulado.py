import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.telegram import simulated


class Command(BaseCommand):
    help = "Faz o papel do celular no Telegram fictício. Só funciona com DEPHUS_SIMULATED_AI."

    def add_arguments(self, parser):
        parser.add_argument("comando", choices=["enviar", "tocar", "mensagens", "falhar", "limpar"])
        parser.add_argument("valor", nargs="?", default="")
        parser.add_argument("--conta", type=int, default=1000)
        parser.add_argument("--grupo", action="store_true")

    def handle(self, *args, **options):
        if not settings.AI_SIMULATED:
            raise CommandError("Ligue DEPHUS_SIMULATED_AI para usar o Telegram fictício.")
        value = options["valor"]
        match options["comando"]:
            case "enviar":
                simulated.write(value, options["conta"], options["grupo"])
            case "tocar":
                if not simulated.tap(value, options["conta"]):
                    raise CommandError("Nenhuma mensagem tem esse botão.")
            case "falhar":
                simulated.fail(int(value))
            case "limpar":
                simulated.reset()
            case "mensagens":
                found = simulated.messages()
                self.stdout.write(json.dumps(found, ensure_ascii=False, indent=1))
