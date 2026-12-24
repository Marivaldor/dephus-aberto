"""Uma rodada por minuto: usos aprovados e, a cada hora, a lista de ferramentas de cada servidor.
Nenhuma chamada acontece dentro de uma transação."""

import logging
from datetime import timedelta
from time import monotonic

from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.crypto import decrypt
from apps.core.db import data_scope
from apps.mcp import content, services
from apps.mcp.client import Client, Failure
from apps.mcp.models import Call, Server, ServerTool, State, Status
from apps.notifications.models import Kind
from apps.notifications.services import notify
from apps.policy import gate

logger = logging.getLogger(__name__)

EVERY = timedelta(hours=1)
BUDGET = 45
LOCK = 180
PER_CYCLE = 10
STALE = timedelta(minutes=3)  # mais que o tempo máximo de uma chamada
MAX_ATTEMPTS = 5


def _client(server: Server) -> Client:
    token = decrypt(server.token) if server.token else ""
    return Client(server.url, token, server.version)


def _tell(item: Call, title: str, body: str) -> None:
    notify(item.context, kind=Kind.ALERT, title=title, body=body, source="mcp-usos", link="/mcp")


def _close(item: Call, status: Status, error="", result="") -> None:
    """O dono aprovou e conta com a resposta. O aviso não leva o que o servidor escreveu."""
    if not services.finish(
        Call.objects.filter(pk=item.pk, finished_at=None), status, error, result=result
    ):
        return
    where = f"{item.tool}, em {item.server_name}"
    done = status == Status.DONE
    _tell(
        item, f"Uso de servidor MCP: {status.label.lower()}", where if done else f"{where}. {error}"
    )
    record(
        "mcp.ferramenta_usada",
        user_id=item.owner_id,
        context_id=item.context_id,
        target=str(item.pk),
        details={"ferramenta": item.tool, "situacao": status.value},
    )


def _refusal(item: Call) -> str:
    if item.server is None:
        return "O servidor saiu do Dephus."
    if item.context.is_blocked:
        return "O contexto exige autorização formal."
    tool = item.server.tools.filter(name=item.tool).first()
    if tool is None or not tool.usable or tool.fingerprint != item.fingerprint:
        return "A ferramenta mudou ou foi desligada depois da aprovação."
    if item.server.state == State.BLOCKED:
        return "O servidor está suspenso."
    return ""


def _claim(owner_id) -> tuple[Call, ServerTool] | None:
    with data_scope(owner_id):
        if gate.is_stopped(owner_id):
            return None
        now = timezone.now()
        rows = Call.objects.select_for_update(of=["self"], skip_locked=True)
        rows = rows.select_related("server", "context").filter(owner_id=owner_id)
        for item in (
            rows.filter(status=Status.QUEUED).exclude(retry_at__gt=now).order_by("created_at")
        ):
            if reason := _refusal(item):
                _close(item, Status.CANCELLED, reason)
                continue
            item.attempts += 1
            Call.objects.filter(pk=item.pk).update(
                status=Status.RUNNING, attempts=item.attempts, changed_at=now
            )
            return item, item.server.tools.get(name=item.tool)
    return None


def _run(item: Call, tool: ServerTool) -> None:
    try:
        with _client(item.server) as api:
            text, failed = content.result(api.call(item.tool, item.arguments, tool.schema))
    except Failure as exc:
        with data_scope(item.owner_id):
            _failed(item, exc)
        return
    with data_scope(item.owner_id):
        if failed:
            _close(item, Status.REFUSED, "O servidor respondeu com erro.", text)
        else:
            _close(item, Status.DONE, "", text)


def _failed(item: Call, failure: Failure) -> None:
    services.after_call(item.server_id, failure)
    if failure.kind == "incerto":
        reason = f"{failure} O Dephus não repete. Confira no serviço antes de pedir de novo."
        _close(item, Status.UNCERTAIN, reason)
    elif failure.kind in ("fora", "ritmo", "versao") and item.attempts < MAX_ATTEMPTS:
        now = timezone.now()  # nada foi feito lá: repetir é seguro
        wait = failure.wait or 15 * 2**item.attempts
        Call.objects.filter(pk=item.pk, finished_at=None).update(
            status=Status.QUEUED,
            retry_at=now + timedelta(seconds=wait),
            error=str(failure),
            changed_at=now,
        )
    else:
        _close(item, Status.FAILED, str(failure))


def _due(owner_id) -> Server | None:
    with data_scope(owner_id):
        if gate.is_stopped(owner_id):
            return None
        rows = Server.objects.select_related("context").filter(
            owner_id=owner_id, next_at__lte=timezone.now()
        )
        rows = rows.exclude(state=State.BLOCKED).order_by("next_at")
        return next((s for s in rows if not s.context.is_blocked), None)


def _current(server: Server) -> Server | None:
    """O servidor como está agora, travado, ou None se foi removido ou trocou de token."""
    rows = Server.objects.select_for_update(of=["self"]).select_related("context")
    return rows.filter(pk=server.pk, token=server.token).first()


def _check(server: Server) -> None:
    try:
        with _client(server) as api:
            api.discover()
            announced, cut = api.tools()
            version = api.version
    except Failure as exc:
        with data_scope(server.owner_id):
            if found := _current(server):
                services.note_failure(found, exc)
        return
    rows = [content.review(tool) for tool in announced]
    found = {row["name"]: row for row in rows if row}
    with data_scope(server.owner_id):
        if (server := _current(server)) is None:
            return
        _keep(server, found)
        left = len(rows) - sum(row is not None for row in rows)
        gaps = ["Só as primeiras ferramentas foram lidas."] if cut else []
        gaps += [f"Ferramentas com nome inválido: {left}."] if left else []
        now = timezone.now()
        if server.state == State.CHECKING:
            record(
                "mcp.conectado",
                user_id=server.owner_id,
                context_id=server.context_id,
                target=str(server.pk),
            )
        server.state, server.version, server.gap = State.CONNECTED, version, " ".join(gaps)
        server.failures, server.error = 0, ""
        server.checked_at, server.next_at = now, now + EVERY
        server.save()


def _keep(server: Server, found: dict) -> None:
    current = {tool.name: tool for tool in server.tools.all()}
    # Uma ferramenta que sumiu volta desligada, mesmo que reapareça igual.
    server.tools.exclude(name__in=found).delete()
    paused = []
    for name, fields in found.items():
        tool = current.get(name)
        if tool is None:
            ServerTool.objects.create(
                owner_id=server.owner_id, context_id=server.context_id, server=server, **fields
            )
            continue
        before = tool.usable
        for key, value in fields.items():
            setattr(tool, key, value)
        tool.save()
        if before and not tool.usable:
            paused.append(name)
    if paused:
        names = ", ".join(paused[:5])
        notify(
            server.context,
            kind=Kind.ALERT,
            title="Ferramenta MCP mudou e foi pausada",
            body=f"{server.name}: {names}. Confira a nova definição antes de liberar.",
            source="mcp-mudancas",
            link="/mcp",
        )


def _start(owner_id) -> bool:
    with data_scope(owner_id):
        services.prune(owner_id)
        mine = Call.objects.filter(owner_id=owner_id)
        if gate.is_stopped(owner_id):
            services.drop_calls(mine, "Cancelada pela parada geral.")
        # O processo caiu no meio. Não há como saber se o pedido chegou, então não há repetição.
        old = timezone.now() - STALE
        for item in mine.select_related("context").filter(
            status=Status.RUNNING, changed_at__lt=old
        ):
            _close(
                item,
                Status.UNCERTAIN,
                "O Dephus foi interrompido durante o uso. Confira no serviço antes de repetir.",
            )
        return not gate.is_stopped(owner_id) and (
            Server.objects.filter(owner_id=owner_id).exists()
            or mine.filter(Q(status=Status.QUEUED)).exists()
        )


def run(owner_id) -> None:
    """Uma rodada. Duas ao mesmo tempo só gastariam consultas, então a segunda desiste."""
    key = f"mcp:rodada:{owner_id}"
    if not cache.add(key, "1", LOCK):
        return
    try:
        if not _start(owner_id):
            return
        started = monotonic()
        for _ in range(PER_CYCLE):
            if monotonic() - started > BUDGET or (claimed := _claim(owner_id)) is None:
                break
            _run(*claimed)
        for _ in range(services.MAX_SERVERS):
            if monotonic() - started > BUDGET or (server := _due(owner_id)) is None:
                break
            _check(server)
    finally:
        cache.delete(key)
