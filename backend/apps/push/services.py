import json
import re

from django.utils import timezone

from apps.audit.services import record
from apps.core.crypto import encrypt
from apps.gcalendar.services import Refused, parse_key
from apps.push.models import Connection, Device, State

PACKAGE = "app.dephus.dephus"
PROJECT = re.compile(r"[a-z][a-z0-9-]{4,28}[a-z0-9]")
FID = re.compile(r"[A-Za-z0-9_-]{10,200}")
MAX_FILE = 50_000
MAX_DEVICES = 10


def _app(text: str) -> dict:
    """Do `google-services.json`, só a identificação do aplicativo do Dephus."""
    wrong = Refused(
        "Este não é o arquivo google-services.json do aplicativo. Baixe de novo nas configurações "
        "do projeto no Firebase."
    )
    try:
        data = json.loads(text) if len(text) <= MAX_FILE else None
        project, clients = data["project_info"], data["client"]
        found = next(
            (
                row
                for row in clients
                if row["client_info"]["android_client_info"]["package_name"] == PACKAGE
            ),
            None,
        )
        if found is None:
            raise Refused(f"No Firebase, registre o aplicativo Android com o nome {PACKAGE}.")
        options = {
            "projectId": project["project_id"],
            "messagingSenderId": project["project_number"],
            "appId": found["client_info"]["mobilesdk_app_id"],
            "apiKey": found["api_key"][0]["current_key"],
        }
    except (ValueError, KeyError, IndexError, TypeError):
        raise wrong from None
    if not all(isinstance(value, str) and 0 < len(value) <= 200 for value in options.values()):
        raise wrong
    if not PROJECT.fullmatch(options["projectId"]):
        raise wrong
    return options


def configure(owner, key_text: str, app_text: str, http) -> None:
    options, key = _app(app_text), parse_key(key_text)
    if json.loads(key_text).get("project_id") != options["projectId"]:
        raise Refused("Os dois arquivos são de projetos diferentes.")
    previous = Connection.objects.filter(owner=owner).first()
    if previous and previous.project != options["projectId"]:
        Device.objects.filter(owner=owner).delete()  # o registro vale só no projeto anterior
    Connection.objects.filter(owner=owner).delete()
    Connection.objects.create(
        owner=owner, key=encrypt(json.dumps(key)), project=options["projectId"], options=options
    )
    record("celular.chave_gravada", request=http, user_id=owner.pk)


def disconnect(owner, http) -> None:
    Device.objects.filter(owner=owner).delete()
    if Connection.objects.filter(owner=owner).delete()[0]:
        record("celular.desligado", request=http, user_id=owner.pk)


def register(owner, session: int, fid: str, name: str, http) -> None:
    if not FID.fullmatch(fid):
        raise Refused("O código do aparelho não é válido.")
    if not Connection.objects.filter(owner=owner).exists():
        raise Refused("As notificações no celular ainda não foram configuradas.")
    mine = Device.objects.filter(owner=owner)
    if mine.filter(fid=fid, session=session).exists():
        return
    mine.filter(fid=fid).delete()  # entrou de novo no mesmo aparelho
    mine.filter(session=session).delete()
    if mine.count() >= MAX_DEVICES:
        raise Refused("Há aparelhos demais. Encerre uma sessão antiga em Sessões.")
    Device.objects.create(owner=owner, session=session, fid=fid, name=name[:60] or "Celular")
    record("celular.aparelho_registrado", request=http, user_id=owner.pk)


def request_test(owner) -> None:
    connection = Connection.objects.filter(owner=owner, state=State.READY).first()
    if connection is None or not Device.objects.filter(owner=owner).exists():
        raise Refused("Entre no aplicativo e permita as notificações antes de testar.")
    connection.test_requested, connection.retry_at = True, None
    connection.save()


def touched(connection: Connection) -> None:
    connection.sent_at, connection.failures = timezone.now(), 0
    connection.error, connection.retry_at = "", None
