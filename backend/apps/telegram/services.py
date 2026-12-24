import hashlib
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.crypto import encrypt
from apps.telegram.models import Connection, Delivery, Permission, State, Status

TOKEN = re.compile(r"\d{5,20}:[A-Za-z0-9_-]{20,100}")
CODE_TTL = timedelta(minutes=10)
KEEP = timedelta(days=30)
SIGNAL_TTL = 120


class Refused(Exception):
    """O texto é mostrado ao dono."""


class Gone(Exception):
    """A conexão mudou ou foi desfeita enquanto o Telegram respondia."""


def lock(owner_id, mark: str) -> Connection:
    """`mark` é o token cifrado que estava em uso. Se mudou, nada do que chegou vale mais."""
    found = Connection.objects.select_for_update(of=["self"]).filter(owner_id=owner_id).first()
    if found is None or not mark or found.token != mark:
        raise Gone
    return found


def configure(owner, token: str, http) -> None:
    if not TOKEN.fullmatch(token):
        raise Refused("Este não parece um token de bot. Copie de novo a linha do @BotFather.")
    _forget(owner.pk)
    values = {"token": encrypt(token), "state": State.CHECKING, "can_approve": False}
    Connection.objects.create(owner=owner, **values)
    record("telegram.token_gravado", request=http, user_id=owner.pk)


def _drop_deliveries(owner_id, reason: str) -> None:
    mine = Delivery.objects.filter(owner_id=owner_id)
    mine.filter(follow=True).update(follow=False)
    mine.filter(status=Status.QUEUED).update(
        status=Status.CANCELLED, finished_at=timezone.now(), error=reason
    )


def cancel(item: Delivery) -> bool:
    """Tira da fila a mensagem inteira, com os avisos que sairiam juntos."""
    waiting = Delivery.objects.filter(group=item.group, status=Status.QUEUED)
    return bool(
        waiting.update(
            status=Status.CANCELLED, finished_at=timezone.now(), error="Cancelada por você."
        )
    )


def _forget(owner_id) -> None:
    _drop_deliveries(owner_id, "Telegram desconectado.")
    Connection.objects.filter(owner_id=owner_id).delete()


def disconnect(owner, http) -> None:
    """Apaga token, conta e código. As permissões voltam ao padrão."""
    _forget(owner.pk)
    Permission.objects.filter(owner=owner).delete()
    Connection.objects.create(owner=owner, state=State.REVOKED)
    record("telegram.desconectado", request=http, user_id=owner.pk)


def retry(connection: Connection) -> None:
    if connection.state != State.BLOCKED:
        raise Refused("A conexão não está suspensa.")
    # Volta a conferir o bot. A conta já vinculada é mantida.
    connection.state, connection.failures = State.CHECKING, 0
    connection.error, connection.retry_at = "", None
    connection.save()


def _digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def create_code(connection: Connection, http) -> str:
    if connection.state not in (State.READY, State.LINKED):
        raise Refused("Espere a conferência do bot terminar.")
    code = secrets.token_urlsafe(24)
    connection.code_hash = _digest(code)
    connection.code_expires_at = timezone.now() + CODE_TTL
    connection.save()
    record("telegram.codigo_criado", request=http, user_id=connection.owner_id)
    return code


def link(connection: Connection, code: str, chat_id: int, name: str) -> bool:
    """Vale uma vez e por dez minutos. Uma conta nova substitui a anterior."""
    expected, limit = connection.code_hash, connection.code_expires_at
    if not expected or limit <= timezone.now():
        return False
    if not secrets.compare_digest(expected, _digest(code)):
        return False
    if connection.chat_id != chat_id:
        connection.can_approve = False
        connection.conversation = connection.context = None
        _drop_deliveries(connection.owner_id, "A conta mudou.")
    connection.chat_id, connection.account_name = chat_id, name[:160]
    connection.linked_at = timezone.now()
    connection.code_hash, connection.code_expires_at = "", None
    connection.state = State.LINKED
    connection.save()
    record("telegram.conta_vinculada", user_id=connection.owner_id)
    return True


def is_blocked(context: Context) -> bool:
    """Contexto que exige autorização formal e ainda não a tem: nada dele vai ao Telegram."""
    return context.requires_authorization and not context.authorization_reference


def default_permission(context: Context) -> Permission:
    """A autorização registrada pode ter sido dada só para a IA: aqui, o dono liga um a um."""
    return Permission(
        owner_id=context.owner_id, context=context, notices=not context.requires_authorization
    )


class Rules:
    """O que cada contexto pode enviar agora. Consulte de novo a cada envio."""

    def __init__(self, owner_id):
        self.contexts = {c.pk: c for c in Context.objects.filter(owner_id=owner_id)}
        self.saved = {p.context_id: p for p in Permission.objects.filter(owner_id=owner_id)}

    def allows(self, context_id, what: str) -> bool:
        context = self.contexts.get(context_id)
        if context is None or is_blocked(context):
            return False
        return getattr(self.saved.get(context_id) or default_permission(context), what)

    def allowed(self, what: str) -> list[Context]:
        return [c for c in self.contexts.values() if self.allows(c.pk, what)]


def pulse(owner_id) -> None:
    cache.set(f"telegram:sinal:{owner_id}", timezone.now(), SIGNAL_TTL)


def seen_at(owner_id):
    return cache.get(f"telegram:sinal:{owner_id}")


def is_degraded(connection: Connection) -> bool:
    active = connection.state in (State.CHECKING, State.READY, State.LINKED)
    return active and (connection.failures >= 2 or seen_at(connection.owner_id) is None)


def address(path: str) -> str:
    return settings.PUBLIC_URL + path


def prune(owner_id) -> None:
    Delivery.objects.filter(owner_id=owner_id, created_at__lt=timezone.now() - KEEP).delete()
