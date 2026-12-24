import json
import re
from datetime import datetime, timedelta

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from django.db import transaction
from django.utils import timezone

from apps.agenda.models import Calendar, calendars
from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.crypto import encrypt
from apps.gcalendar.models import Connection, State, Status, Submission

PROVIDER = "google"
EMAIL = re.compile(r"[a-z0-9.-]{3,200}@[a-z0-9.-]{1,80}\.gserviceaccount\.com")
CALENDAR = re.compile(r"[A-Za-z0-9._%+#-]{1,200}@[A-Za-z0-9.-]{3,90}")
WRITERS = {"writer", "owner", "writerWithoutPrivateAccess"}
MAX_CALENDARS = 20
MAX_KEY = 10_000
KEEP = timedelta(days=30)
FINISHED = [Status.SENT, Status.UNCERTAIN, Status.FAILED, Status.CANCELLED]
CREATE = "google-agenda.criar"


class Refused(Exception):
    """O texto é mostrado ao dono."""


class Gone(Exception):
    """A conexão mudou ou foi desfeita enquanto o Google respondia."""


def mine(owner_id):
    return Calendar.objects.filter(owner_id=owner_id, provider=PROVIDER)


def lock(owner_id, mark: str) -> Connection:
    """`mark` é a chave cifrada que estava em uso. Se mudou, nada do que chegou vale mais."""
    found = Connection.objects.select_for_update(of=["self"]).filter(owner_id=owner_id).first()
    if found is None or not mark or found.key != mark:
        raise Gone
    return found


def parse_key(text: str) -> dict:
    """Do arquivo do Google, só o necessário. Os endereços que vêm nele são ignorados."""
    wrong = Refused(
        "Este não é o arquivo JSON da chave de uma conta de serviço. Gere a chave no Google Cloud, "
        "no tipo JSON, e envie o arquivo sem alterar."
    )
    try:
        data = json.loads(text) if len(text) <= MAX_KEY else None
    except ValueError:
        raise wrong from None
    if not isinstance(data, dict) or data.get("type") != "service_account":
        raise wrong
    fields = {
        "email": data.get("client_email"),
        "key_id": data.get("private_key_id"),
        "private_key": data.get("private_key"),
    }
    if not all(isinstance(value, str) and value for value in fields.values()):
        raise wrong
    if not EMAIL.fullmatch(fields["email"]):
        raise wrong
    try:
        key = load_pem_private_key(fields["private_key"].encode(), password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise wrong from None
    if not isinstance(key, RSAPrivateKey) or key.key_size < 2048:
        raise wrong
    return fields


def configure(connection: Connection, text: str, http) -> None:
    key = parse_key(text)
    # Os calendários escolhidos ficam. Se a conta for outra, precisam ser compartilhados com ela.
    connection.key, connection.email = encrypt(json.dumps(key)), key["email"]
    connection.state, connection.failures = State.CHECKING, 0
    connection.error, connection.retry_at = "", None
    connection.save()
    mine(connection.owner_id).update(next_at=None)
    record("google_agenda.chave_gravada", request=http, user_id=connection.owner_id)


def retry(connection: Connection) -> None:
    if connection.state != State.BLOCKED:
        raise Refused("A conexão não está suspensa.")
    connection.state, connection.failures = State.CHECKING, 0
    connection.error, connection.retry_at = "", None
    connection.save()


def refresh(connection: Connection) -> None:
    """Antecipa a próxima leitura. Não passa por cima da pausa que o Google pediu."""
    if connection.state != State.CONNECTED:
        raise Refused("O Google Agenda não está conectado.")
    mine(connection.owner_id).update(next_at=None)


def finish(rows, status: Status, error="", **changes) -> int:
    now = timezone.now()
    return rows.update(status=status, error=error, finished_at=now, changed_at=now, **changes)


def drop_submissions(rows, reason: str) -> None:
    sure = rows.filter(status=Status.QUEUED, doubtful=False)
    finish(sure, Status.CANCELLED, reason)
    in_doubt = rows.filter(status__in=[Status.QUEUED, Status.SENDING, Status.VERIFYING])
    finish(in_doubt, Status.UNCERTAIN, f"{reason} Confira no Google se o compromisso foi criado.")


def cancel(item: Submission) -> bool:
    waiting = Submission.objects.filter(pk=item.pk, status=Status.QUEUED, doubtful=False)
    return bool(finish(waiting, Status.CANCELLED, "Cancelado por você."))


def forget(rows, reason: str) -> None:
    """Apaga a cópia local. O que outros módulos derivaram dela sai junto, por post_delete."""
    drop_submissions(Submission.objects.filter(calendar__in=rows), reason)
    for calendar in rows:
        calendar.delete()


def disconnect(connection: Connection, http) -> None:
    """Apaga chave, calendários, cópias e fila. O histórico dos envios fica."""
    owner_id = connection.owner_id
    forget(mine(owner_id), "Google Agenda desconectado.")
    connection.delete()
    Connection.objects.create(owner_id=owner_id, state=State.REVOKED)
    record("google_agenda.desconectado", request=http, user_id=owner_id)


def _log(action: str, calendar: Calendar, http, **details) -> None:
    record(
        action,
        request=http,
        user_id=calendar.owner_id,
        context_id=calendar.context_id,
        target=str(calendar.pk),
        details=details,
    )


def add(connection: Connection, external_id: str, context: Context, http) -> Calendar:
    if connection.state != State.CONNECTED:
        raise Refused("O Google Agenda não está conectado.")
    if context.is_blocked:
        raise Refused("Este contexto exige autorização formal antes de receber dados.")
    if not CALENDAR.fullmatch(external_id):
        raise Refused(
            "Este não parece um código de calendário. No principal, ele é o endereço da conta. Nos "
            "outros, termina com @group.calendar.google.com."
        )
    if mine(connection.owner_id).filter(external_id__iexact=external_id).exists():
        raise Refused("Este calendário já pertence a um contexto.")
    if mine(connection.owner_id).count() >= MAX_CALENDARS:
        raise Refused(f"O limite é de {MAX_CALENDARS} calendários.")
    calendar = Calendar.objects.create(
        owner_id=connection.owner_id, context=context, provider=PROVIDER, external_id=external_id
    )
    _log("google_agenda.calendario_adicionado", calendar, http)
    return calendar


def remove(calendar: Calendar, http) -> None:
    _log("google_agenda.calendario_removido", calendar, http)
    forget([calendar], "Calendário removido do Dephus.")


def allow_write(calendar: Calendar, allowed: bool, http) -> None:
    if allowed and calendar.role not in WRITERS:
        raise Refused(
            "O Google deu só leitura. No compartilhamento do calendário, troque a permissão da "
            "conta de serviço para fazer alterações nos eventos e atualize aqui."
        )
    calendar.can_write = allowed
    calendar.save(update_fields=["can_write"])
    if not allowed:
        waiting = Submission.objects.filter(calendar=calendar, status=Status.QUEUED)
        drop_submissions(waiting, "A escrita neste calendário foi desligada.")
    _log("google_agenda.escrita_alterada", calendar, http, permitida=allowed)


def is_degraded(connection: Connection) -> bool:
    if connection.state == State.CHECKING:
        return connection.failures >= 2
    if connection.state != State.CONNECTED:
        return False
    return connection.failures >= 2 or any(
        c.error or c.is_stale for c in calendars().filter(provider=PROVIDER)
    )


def prune(owner_id) -> None:
    old = timezone.now() - KEEP
    Submission.objects.filter(owner_id=owner_id, status__in=FINISHED, created_at__lt=old).delete()


# Escrita: chamada só pelo portão, depois da aprovação. Nada sai daqui; o worker envia.


def writable(context):
    return calendars().filter(context=context, provider=PROVIDER, can_write=True)


def queue_event(context, arguments) -> str:
    from apps.gcalendar.tasks import run

    calendar = writable(context).filter(external_id=arguments["calendario"]).first()
    if calendar is None:
        return "Nada foi enviado. O calendário saiu do Dephus ou a escrita nele foi desligada."
    Submission.objects.create(
        owner_id=context.owner_id,
        context=context,
        calendar=calendar,
        calendar_name=str(calendar),
        title=arguments["titulo"],
        location=arguments["local"],
        starts_at=datetime.fromisoformat(arguments["inicio"]),
        ends_at=datetime.fromisoformat(arguments["fim"]),
    )
    transaction.on_commit(lambda: run.delay(str(context.owner_id)))  # sem esperar o minuto
    return "Na fila de envio. O resultado aparece em Calendários externos e na Operação."
