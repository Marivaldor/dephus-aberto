import json
import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.contexts.models import AutonomyLevel, Context
from apps.core.crypto import decrypt, encrypt
from apps.core.db import data_scope
from apps.mcp import content
from apps.mcp.client import Client, Failure, private_allowed
from apps.mcp.models import Call, Mode, Server, ServerTool, State, Status

USE = "mcp.usar-ferramenta"
PREFIX = "mcp_"
MAX_SERVERS = 10
MAX_ENABLED = 20  # por contexto: cada uma ocupa espaço em todo pedido ao modelo
MAX_ARGUMENTS = 20_000
KEEP = timedelta(days=30)
FINISHED = [Status.DONE, Status.REFUSED, Status.UNCERTAIN, Status.FAILED, Status.CANCELLED]


class Refused(Exception):
    """O texto é mostrado ao dono."""


def _log(action: str, server: Server, http=None, **details) -> None:
    record(
        action,
        request=http,
        user_id=server.owner_id,
        context_id=server.context_id,
        target=str(server.pk),
        details=details,
    )


def _address(url: str) -> str:
    wrong = Refused("Informe o endereço completo do servidor, como https://exemplo.com/mcp.")
    try:
        address = urlsplit(url)
        address.port  # noqa: B018  (uma porta inválida só aparece aqui)
    except ValueError:
        raise wrong from None
    if not re.fullmatch(r"https?://[!-~]{3,490}", url) or not address.hostname:
        raise wrong
    if address.username is not None or address.password is not None or address.fragment:
        raise Refused("Não coloque usuário nem senha no endereço. Use o campo do token.")
    if address.scheme == "http" and not private_allowed(address):
        raise Refused(
            "O endereço precisa começar com https. Servidor da sua rede só entra se estiver em "
            "DEPHUS_MCP_PRIVATE_HOSTS."
        )
    return url


def _token(text: str) -> str:
    if text and not re.fullmatch(r"[!-~]{8,4000}", text):
        raise Refused("O token tem caracteres inválidos ou é curto demais.")
    return encrypt(text) if text else ""


def add(context: Context, name: str, url: str, token: str, http) -> Server:
    if context.is_blocked:
        raise Refused("Este contexto exige autorização formal antes de falar com outro sistema.")
    name = " ".join(content.visible(name).split())
    if not 1 <= len(name) <= 60:
        raise Refused("Dê um nome de até 60 letras ao servidor.")
    url, token = _address(url), _token(token)
    rows = Server.objects.filter(owner_id=context.owner_id)
    if rows.count() >= MAX_SERVERS:
        raise Refused(f"O limite é de {MAX_SERVERS} servidores.")
    if rows.filter(context=context, url=url).exists():
        raise Refused("Este servidor já está neste contexto.")
    if rows.filter(context=context, name__iexact=name).exists():
        raise Refused("Já há um servidor com este nome neste contexto.")
    server = Server.objects.create(
        owner_id=context.owner_id, context=context, name=name, url=url, token=token
    )
    _log("mcp.servidor_adicionado", server, http, endereco=urlsplit(url).hostname)
    return server


def check_again(server: Server) -> None:
    server.state, server.failures, server.error = State.CHECKING, 0, ""
    server.next_at = timezone.now()
    server.save()


def change_token(server: Server, token: str, http) -> None:
    server.token = _token(token)
    check_again(server)
    _log("mcp.token_gravado", server, http)


def refresh(server: Server) -> None:
    """Antecipa a leitura. Não passa por cima de uma suspensão."""
    if server.state == State.BLOCKED:
        raise Refused("O servidor está suspenso. Use Tentar de novo.")
    server.next_at = timezone.now()
    server.save(update_fields=["next_at"])


def finish(rows, status: Status, error="", **changes) -> int:
    now = timezone.now()
    return rows.update(
        status=status, error=error[:300], arguments={}, finished_at=now, changed_at=now, **changes
    )


def cancel(item: Call) -> bool:
    waiting = Call.objects.filter(pk=item.pk, status=Status.QUEUED)
    return bool(finish(waiting, Status.CANCELLED, "Cancelada por você."))


def drop_calls(rows, reason: str) -> None:
    finish(rows.filter(status=Status.QUEUED), Status.CANCELLED, reason)


def remove(server: Server, http) -> None:
    """Apaga o endereço, o token e as ferramentas. O histórico dos usos fica até vencer."""
    drop_calls(server.calls, "O servidor saiu do Dephus.")
    running = server.calls.filter(status=Status.RUNNING)
    finish(running, Status.UNCERTAIN, "O servidor saiu do Dephus. Confira nele o que aconteceu.")
    _log("mcp.servidor_removido", server, http)
    server.delete()


def set_mode(tool: ServerTool, mode: str, seen: str, http) -> None:
    """`seen` é a impressão digital da definição que estava na tela."""
    if mode not in Mode.values:
        raise Refused("Escolha uma das opções.")
    if mode:
        if tool.problem:
            raise Refused(tool.problem)
        if seen != tool.fingerprint:
            raise Refused("A ferramenta mudou desde que você abriu a tela. Confira de novo.")
        if mode == Mode.FREE and not tool.read_only:
            raise Refused(
                "O servidor não declara que esta ferramenta só consulta. Ela precisa perguntar."
            )
        others = ServerTool.objects.filter(context=tool.context_id).exclude(mode="")
        if others.exclude(pk=tool.pk).count() >= MAX_ENABLED:
            raise Refused(f"O limite é de {MAX_ENABLED} ferramentas ligadas por contexto.")
        tool.approved = tool.fingerprint
        tool.approved_text = content.explained(tool.description, tool.schema)
    else:
        tool.approved = tool.approved_text = ""
        waiting = tool.server.calls.filter(tool=tool.name)
        drop_calls(waiting, "A ferramenta foi desligada.")
    tool.mode = mode
    tool.save()
    _log(
        "mcp.ferramenta_alterada", tool.server, http, ferramenta=tool.name, uso=mode or "desligada"
    )


def late(owner_id) -> list[Server]:
    """Com falha ou sem leitura recente. Contexto sem autorização não é lido de propósito."""
    rows = Server.objects.select_related("context").filter(owner_id=owner_id)
    return [
        s
        for s in rows
        if not s.context.is_blocked and (s.state == State.BLOCKED or s.failures >= 2 or s.is_stale)
    ]


def prune(owner_id) -> None:
    old = timezone.now() - KEEP
    Call.objects.filter(owner_id=owner_id, status__in=FINISHED, created_at__lt=old).delete()


# Uso pelo chat


def offered(context: Context) -> list[ServerTool]:
    if context.is_blocked or context.autonomy_level < AutonomyLevel.COPILOT:
        return []
    rows = ServerTool.objects.select_related("server").filter(context=context).exclude(mode="")
    return [t for t in rows if t.usable and t.server.state == State.CONNECTED]


def public_name(tool: ServerTool) -> str:
    """Nome único entre servidores, só com os caracteres que os provedores de IA aceitam."""
    return f"{PREFIX}{re.sub(r'[^A-Za-z0-9_-]', '_', tool.name)[:40]}_{tool.pk.hex[:8]}"


def find(context: Context, name: str) -> ServerTool | None:
    return next((t for t in offered(context) if public_name(t) == name), None)


def parse(arguments: str) -> dict:
    found = json.loads(arguments or "{}")
    if not isinstance(found, dict):
        raise ValueError
    if len(json.dumps(found, ensure_ascii=False)) > MAX_ARGUMENTS:
        raise Refused("Os argumentos são grandes demais.")
    return found


def note_failure(server: Server, failure: Failure) -> None:
    """Chame no escopo do dono, com `server` travado."""
    server.error = str(failure)
    if failure.kind in ("chave", "recusado"):
        if server.state != State.BLOCKED:
            _log("mcp.servidor_suspenso", server)
        server.state = State.BLOCKED
    else:
        if failure.kind != "ritmo":  # a pausa pedida não é defeito
            server.failures = min(server.failures + 1, 10)
        wait = failure.wait or min(3600, 60 * 2**server.failures)
        server.next_at = timezone.now() + timedelta(seconds=wait)
    server.save()


def after_call(server_id, failure: Failure) -> None:
    """Uma falha de uso só diz algo sobre o servidor quando é do acesso ou da versão."""
    if failure.kind not in ("chave", "versao"):
        return
    server = Server.objects.select_for_update(of=["self"]).filter(pk=server_id).first()
    if server is None:
        return
    if failure.kind == "chave":
        note_failure(server, failure)
    else:
        server.next_at = timezone.now()
        server.save(update_fields=["next_at"])


def use(tool: ServerTool, arguments: dict) -> tuple[str, bool]:
    """Uso sem pergunta, já liberado pelo dono. Chame fora de transação. Devolve texto e sucesso."""
    server = tool.server
    try:
        token = decrypt(server.token) if server.token else ""
        with Client(server.url, token, server.version) as api:
            text, failed = content.result(api.call(tool.name, arguments, tool.schema))
    except Failure as exc:
        with data_scope(server.owner_id, server.context_id):
            after_call(server.pk, exc)
        return str(exc), False
    return text, not failed


def argument_lines(arguments: dict) -> list[str]:
    """O que o pedido mostra. É tudo o que sai daqui, sem resumo."""
    lines = [
        f"{key}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}"
        for key, value in arguments.items()
    ]
    if any(content.visible(line) != line for line in lines):
        lines.append("Atenção: há caracteres invisíveis nestes dados.")
    return lines or ["Sem argumentos"]


# Chamada só pelo portão, depois da aprovação. Nada sai daqui; o worker envia.


def queue_call(context: Context, arguments) -> str:
    from apps.mcp.tasks import run

    tool = next((t for t in offered(context) if str(t.pk) == arguments["ferramenta"]), None)
    if tool is None or tool.fingerprint != arguments["definicao"]:
        return "Nada foi enviado. A ferramenta mudou, foi desligada ou está sem conexão."
    Call.objects.create(
        owner_id=context.owner_id,
        context=context,
        server=tool.server,
        server_name=tool.server.name,
        tool=tool.name,
        fingerprint=tool.fingerprint,
        arguments=arguments["argumentos"],
    )
    transaction.on_commit(lambda: run.delay(str(context.owner_id)))  # sem esperar o minuto
    return "Na fila. O resultado aparece em Servidores MCP."


def results(context: Context, limit=5) -> list[Call]:
    rows = Call.objects.filter(context=context).exclude(status=Status.CANCELLED)
    return list(rows.order_by("-created_at")[:limit])


def has_results(context: Context) -> bool:
    return not context.is_blocked and Call.objects.filter(context=context).exists()
