import re
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.crypto import encrypt
from apps.knowledge.models import Document
from apps.notion import content
from apps.notion.models import Connection, Kind, Page, Source, State, Status, Submission

ORIGIN = "notion"
TOKEN = re.compile(r"(ntn_|secret_)[A-Za-z0-9]{20,200}")
SITE = re.compile(r"([a-z0-9-]+\.)*notion\.(so|com|site)")
MAX_SOURCES = 10
MAX_BODY = 20_000
KEEP = timedelta(days=30)
FINISHED = [Status.SENT, Status.UNCERTAIN, Status.FAILED, Status.CANCELLED]
CREATE = "notion.criar-pagina"


class Refused(Exception):
    """O texto é mostrado ao dono."""


class Gone(Exception):
    """A conexão mudou ou foi desfeita enquanto o Notion respondia."""


def lock(owner_id, mark: str) -> Connection:
    """`mark` é o token cifrado que estava em uso. Se mudou, nada do que chegou vale mais."""
    found = Connection.objects.select_for_update(of=["self"]).filter(owner_id=owner_id).first()
    if found is None or not mark or found.token != mark:
        raise Gone
    return found


def _hurry(pages) -> None:
    pages.exclude(next_at=None).update(next_at=timezone.now())


def configure(connection: Connection, token: str, http) -> None:
    if not TOKEN.fullmatch(token):
        raise Refused("Use o token de uma conexão interna do Notion. Ele começa com ntn_.")
    # As páginas escolhidas ficam. Se o espaço for outro, precisam ser liberadas para a conexão.
    connection.token, connection.state = encrypt(token), State.CHECKING
    connection.failures, connection.error, connection.retry_at = 0, "", None
    connection.save()
    _hurry(Page.objects.filter(owner_id=connection.owner_id))
    record("notion.token_gravado", request=http, user_id=connection.owner_id)


def retry(connection: Connection) -> None:
    if connection.state != State.BLOCKED:
        raise Refused("A conexão não está suspensa.")
    connection.state, connection.failures = State.CHECKING, 0
    connection.error, connection.retry_at = "", None
    connection.save()


def refresh(connection: Connection) -> None:
    """Antecipa a próxima leitura. Não passa por cima da pausa que o Notion pediu."""
    if connection.state != State.CONNECTED:
        raise Refused("O Notion não está conectado.")
    _hurry(Page.objects.filter(owner_id=connection.owner_id))


def finish(rows, status: Status, error="", **changes) -> int:
    now = timezone.now()
    return rows.update(
        status=status, error=error, body="", finished_at=now, changed_at=now, **changes
    )


def drop_submissions(rows, reason: str) -> None:
    finish(rows.filter(status=Status.QUEUED), Status.CANCELLED, reason)
    in_doubt = rows.filter(status__in=[Status.SENDING, Status.VERIFYING])
    finish(in_doubt, Status.UNCERTAIN, f"{reason} Confira no Notion se a página foi criada.")


def cancel(item: Submission) -> bool:
    waiting = Submission.objects.filter(pk=item.pk, status=Status.QUEUED)
    return bool(finish(waiting, Status.CANCELLED, "Cancelada por você."))


def drop(pages) -> None:
    """Apaga páginas, tudo o que está dentro delas e as cópias, com trechos e citações."""
    level = found = set(pages.values_list("pk", flat=True))
    while level:
        level = set(Page.objects.filter(parent__in=level).values_list("pk", flat=True)) - found
        found = found | level
    Document.objects.filter(notion_page__in=found).delete()
    Page.objects.filter(pk__in=found).delete()


def forget(sources, reason: str) -> None:
    drop_submissions(Submission.objects.filter(source__in=sources), reason)
    drop(Page.objects.filter(source__in=sources))
    Source.objects.filter(pk__in=[s.pk for s in sources]).delete()


def disconnect(connection: Connection, http) -> None:
    """Apaga token, páginas, cópias e fila. O histórico dos envios fica."""
    owner_id = connection.owner_id
    forget(list(Source.objects.filter(owner_id=owner_id)), "Notion desconectado.")
    connection.delete()
    Connection.objects.create(owner_id=owner_id, state=State.REVOKED)
    record("notion.desconectado", request=http, user_id=owner_id)


def _log(action: str, source: Source, http, **details) -> None:
    record(
        action,
        request=http,
        user_id=source.owner_id,
        context_id=source.context_id,
        target=str(source.pk),
        details=details,
    )


def parse_link(text: str) -> str:
    wrong = Refused("Cole o link da página ou da base, copiado no Notion em Compartilhar.")
    if not text.startswith("http"):
        address, inside = text, ""
    else:
        try:
            address = urlsplit(text)
        except ValueError:
            raise wrong from None
        if not SITE.fullmatch(address.hostname or ""):
            raise wrong
        # Uma página aberta ao lado de uma base vem no parâmetro `p`.
        inside = parse_qs(address.query).get("p", [""])[0]
        address = address.path
    if not (key := content.key(inside) or content.key(address)):
        raise wrong
    return key


def add(connection: Connection, link: str, context: Context, http) -> Source:
    if connection.state != State.CONNECTED:
        raise Refused("O Notion não está conectado.")
    if context.is_blocked:
        raise Refused("Este contexto exige autorização formal antes de receber dados.")
    key, owner_id = parse_link(link), connection.owner_id
    taken = Page.objects.select_related("source").filter(owner_id=owner_id, external_id=key).first()
    if taken:
        raise Refused(f"Esta página já está no Dephus, dentro de {taken.source}.")
    if Source.objects.filter(owner_id=owner_id).count() >= MAX_SOURCES:
        raise Refused(f"O limite é de {MAX_SOURCES} páginas de entrada.")
    source = Source.objects.create(owner_id=owner_id, context=context)
    Page.objects.create(owner_id=owner_id, context=context, source=source, external_id=key)
    _log("notion.pagina_adicionada", source, http)
    return source


def remove(source: Source, http) -> None:
    _log("notion.pagina_removida", source, http)
    forget([source], "A página de destino saiu do Dephus.")


def allow_write(source: Source, allowed: bool, http) -> None:
    source.can_write = allowed
    source.save(update_fields=["can_write"])
    if not allowed:
        waiting = Submission.objects.filter(source=source, status=Status.QUEUED)
        drop_submissions(waiting, "A escrita nesta página foi desligada.")
    _log("notion.escrita_alterada", source, http, permitida=allowed)


def allow_chat(source: Source, allowed: bool, http) -> None:
    source.use_in_chat = allowed
    source.save(update_fields=["use_in_chat"])
    Document.objects.filter(notion_page__source=source).update(use_in_chat=allowed)
    _log("notion.uso_no_chat_alterado", source, http, permitido=allowed)


def root(source: Source) -> Page | None:
    return source.pages.filter(parent=None).first()


def is_degraded(connection: Connection) -> bool:
    if connection.state == State.CHECKING:
        return connection.failures >= 2
    if connection.state != State.CONNECTED:
        return False
    return connection.failures >= 2 or bool(late(connection.owner_id))


def late(owner_id) -> list[Source]:
    """Com falha ou sem leitura recente. Contexto sem autorização não é lido de propósito."""
    rows = Source.objects.select_related("context").filter(owner_id=owner_id)
    return [s for s in rows if not s.context.is_blocked and (s.error or s.is_stale)]


def prune(owner_id) -> None:
    old = timezone.now() - KEEP
    Submission.objects.filter(owner_id=owner_id, status__in=FINISHED, created_at__lt=old).delete()


# Escrita: chamada só pelo portão, depois da aprovação. Nada sai daqui; o worker envia.


def writable(context: Context) -> list[Source]:
    """Uma base com mais de uma fonte de dados não diz em qual delas a página entraria."""
    if context.is_blocked:
        return []
    rows = Source.objects.filter(context=context, can_write=True, error="")
    return [s for s in rows if (page := root(s)) and target(page)]


def target(page: Page) -> dict | None:
    if page.kind == Kind.PAGE:
        return {"page_id": page.external_id}
    return {"data_source_id": page.data_source} if page.data_source else None


def queue_page(context: Context, arguments) -> str:
    from apps.notion.tasks import run

    source = next((s for s in writable(context) if str(s.pk) == arguments["destino"]), None)
    if source is None:
        return "Nada foi enviado. O destino saiu do Dephus ou a escrita nele foi desligada."
    Submission.objects.create(
        owner_id=context.owner_id,
        context=context,
        source=source,
        source_name=str(source),
        title=arguments["titulo"],
        body=arguments["texto"],
    )
    transaction.on_commit(lambda: run.delay(str(context.owner_id)))  # sem esperar o minuto
    return "Na fila de envio. O resultado aparece em Notion e na Operação."
