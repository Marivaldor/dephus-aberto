import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.crypto import encrypt
from apps.github.models import (
    Check,
    Connection,
    Item,
    Kind,
    Purpose,
    Repository,
    Result,
    State,
    Status,
    Submission,
)

# Só o tipo restrito: ele vale para repositórios escolhidos, com permissões e prazo próprios.
TOKEN = re.compile(r"github_pat_[A-Za-z0-9_]{20,300}")
MAX_REPOSITORIES = 20
MAX_BODY = 20_000
KEEP = timedelta(days=30)
STALE = timedelta(minutes=30)
CODE = [Purpose.BRANCH, Purpose.PULL]
FINISHED = [Status.SENT, Status.UNCERTAIN, Status.FAILED, Status.CANCELLED]
CREATE_ISSUE = "github.criar-issue"
COMMENT = "github.comentar"
URGENT = re.compile(r"(?i)\b(p0|p1|urgent[e]?|critical|cr[ií]tic[ao]|high|alta)\b")
LOW = re.compile(r"(?i)\b(p3|p4|low|baixa)\b")


class Refused(Exception):
    """O texto é mostrado ao dono."""


class Gone(Exception):
    """A conexão mudou ou foi desfeita enquanto o GitHub respondia."""


def lock(owner_id, mark: str) -> Connection:
    """`mark` é o token cifrado que estava em uso. Se mudou, nada do que chegou vale mais."""
    found = Connection.objects.select_for_update(of=["self"]).filter(owner_id=owner_id).first()
    if found is None or not mark or found.token != mark:
        raise Gone
    return found


def configure(connection: Connection, token: str, http) -> None:
    if not TOKEN.fullmatch(token):
        raise Refused(
            "Use um token de acesso restrito, que começa com github_pat_. "
            "Os tokens clássicos dão acesso a tudo e não são aceitos."
        )
    # Os repositórios escolhidos ficam. Se a conta for outra, saem na conferência.
    connection.token, connection.state = encrypt(token), State.CHECKING
    connection.failures, connection.error, connection.retry_at = 0, "", None
    connection.available, connection.listed_at = [], None
    connection.save()
    Repository.objects.filter(owner_id=connection.owner_id).update(next_at=None)
    record("github.token_gravado", request=http, user_id=connection.owner_id)


def retry(connection: Connection) -> None:
    if connection.state != State.BLOCKED:
        raise Refused("A conexão não está suspensa.")
    connection.state, connection.failures = State.CHECKING, 0
    connection.error, connection.retry_at, connection.listed_at = "", None, None
    connection.save()


def refresh(connection: Connection) -> None:
    """Antecipa a próxima leitura. Não passa por cima da pausa que o GitHub pediu."""
    if connection.state != State.CONNECTED:
        raise Refused("O GitHub não está conectado.")
    connection.listed_at = None
    connection.save()
    Repository.objects.filter(owner_id=connection.owner_id).update(next_at=None)


def finish(rows, status: Status, error="", **changes) -> int:
    now = timezone.now()
    return rows.update(
        status=status, error=error, body="", finished_at=now, changed_at=now, **changes
    )


def drop_submissions(rows, reason: str) -> None:
    finish(rows.filter(status=Status.QUEUED), Status.CANCELLED, reason)
    in_doubt = rows.filter(status__in=[Status.SENDING, Status.VERIFYING])
    finish(in_doubt, Status.UNCERTAIN, f"{reason} Confira no GitHub se o envio chegou.")


def cancel(item: Submission) -> bool:
    waiting = Submission.objects.filter(pk=item.pk, status=Status.QUEUED)
    return bool(finish(waiting, Status.CANCELLED, "Cancelada por você."))


def forget(repositories, reason: str) -> None:
    """Apaga a cópia local. O que outros módulos derivaram dela sai junto, por post_delete."""
    drop_submissions(Submission.objects.filter(repository__in=repositories), reason)
    for repository in repositories:
        repository.delete()


def disconnect(connection: Connection, http) -> None:
    """Apaga token, lista, cópias e fila. O histórico dos envios fica, sem o texto."""
    owner_id = connection.owner_id
    forget(Repository.objects.filter(owner_id=owner_id), "GitHub desconectado.")
    connection.delete()
    Connection.objects.create(owner_id=owner_id, state=State.REVOKED)
    record("github.desconectado", request=http, user_id=owner_id)


def add(connection: Connection, github_id: int, context: Context, http) -> Repository:
    if connection.state != State.CONNECTED:
        raise Refused("O GitHub não está conectado.")
    if context.is_blocked:
        raise Refused("Este contexto exige autorização formal antes de receber dados.")
    chosen = next((r for r in connection.available if r["id"] == github_id), None)
    if chosen is None:
        raise Refused("Este repositório não está na lista do token.")
    mine = Repository.objects.filter(owner_id=connection.owner_id)
    if mine.filter(github_id=github_id).exists():
        raise Refused("Este repositório já pertence a um contexto.")
    if mine.count() >= MAX_REPOSITORIES:
        raise Refused(f"O limite é de {MAX_REPOSITORIES} repositórios.")
    repository = Repository.objects.create(
        owner_id=connection.owner_id,
        context=context,
        github_id=github_id,
        name=chosen["name"],
        private=chosen["private"],
    )
    _log("github.repositorio_adicionado", repository, http)
    return repository


def _log(action: str, repository: Repository, http, **details) -> None:
    record(
        action,
        request=http,
        user_id=repository.owner_id,
        context_id=repository.context_id,
        target=str(repository.pk),
        details=details,
    )


def remove(repository: Repository, http) -> None:
    _log("github.repositorio_removido", repository, http)
    forget([repository], "Repositório removido do Dephus.")


def allow_reading(repository: Repository, allowed: bool, http) -> None:
    repository.can_read_code = allowed
    repository.save(update_fields=["can_read_code"])
    _log("github.leitura_de_codigo_alterada", repository, http, permitida=allowed)


def allow_write(repository: Repository, allowed: bool, http) -> None:
    repository.can_write = allowed
    repository.can_push = repository.can_push and allowed
    repository.save(update_fields=["can_write", "can_push"])
    if not allowed:
        waiting = Submission.objects.filter(repository=repository, status=Status.QUEUED)
        finish(waiting, Status.CANCELLED, "A escrita neste repositório foi desligada.")
    _log("github.escrita_alterada", repository, http, permitida=allowed)


def allow_push(repository: Repository, allowed: bool, http) -> None:
    """Código é uma permissão à parte: quem deixa comentar não deixa, com isso, criar ramos."""
    if allowed and not repository.can_write:
        raise Refused("Ligue antes a escrita neste repositório.")
    repository.can_push = allowed
    repository.save(update_fields=["can_push"])
    if not allowed:
        waiting = Submission.objects.filter(
            repository=repository, status=Status.QUEUED, purpose__in=CODE
        )
        finish(waiting, Status.CANCELLED, "O envio de código a este repositório foi desligado.")
    _log("github.envio_de_codigo_alterado", repository, http, permitido=allowed)


def is_degraded(connection: Connection) -> bool:
    if connection.state == State.CHECKING:
        return connection.failures >= 2
    if connection.state != State.CONNECTED:
        return False
    return connection.failures >= 2 or any(
        r.error or is_stale(r) for r in Repository.objects.filter(owner_id=connection.owner_id)
    )


def is_stale(repository: Repository) -> bool:
    return (repository.synced_at or repository.created_at) < timezone.now() - STALE


def prune(owner_id) -> None:
    old = timezone.now() - KEEP
    Submission.objects.filter(owner_id=owner_id, status__in=FINISHED, created_at__lt=old).delete()


# Consultas para os outros módulos. Leem só a cópia local, no escopo de quem chama.


def visible(rows, prefix="repository__"):
    """Repositório de contexto que perdeu a autorização não aparece em lugar nenhum."""
    return rows.exclude(
        context__requires_authorization=True, context__authorization_reference=""
    ).select_related("context", *([prefix.rstrip("_")] if prefix else []))


def repositories():
    return visible(Repository.objects.all(), "")


def readable(context: Context):
    """Repositórios cujos arquivos o chat pode abrir."""
    return repositories().filter(context=context, can_read_code=True)


def missing(context: Context) -> list[str]:
    """O que o dono precisa ligar para o chat usar o GitHub neste contexto."""
    connection = Connection.objects.filter(owner_id=context.owner_id).first()
    state = connection.state if connection else State.REVOKED
    if state == State.REVOKED:
        return ["O GitHub não está conectado. O dono conecta na tela GitHub."]
    if state == State.BLOCKED:
        return ["A conexão com o GitHub está suspensa. O motivo aparece na tela GitHub."]
    rows = list(repositories().filter(context=context))
    if not rows:
        return [
            "O GitHub está conectado, mas nenhum repositório foi adicionado a este contexto. O "
            "dono escolhe os repositórios na tela GitHub, em Acompanhar."
        ]
    if closed := [row.name for row in rows if not row.can_read_code]:
        return [
            f"Sem permissão para abrir o código de {', '.join(closed)}. O dono liga Permitir "
            "leitura do código, em cada repositório, na tela GitHub."
        ]
    return []


def items():
    return visible(Item.objects.all())


def reviews():
    return items().filter(kind=Kind.PULL, review=True, draft=False)


def failing():
    """Falhas no ramo principal e nos pull requests do próprio dono."""
    checks = visible(Check.objects.filter(result=Result.FAILED))
    return checks.exclude(item__isnull=False, item__mine=False).select_related("item")


def priority(item: Item) -> int:
    """0 alta, 1 normal, 2 baixa. O GitHub não tem prioridade própria: vem das etiquetas."""
    text = " ; ".join(item.labels)
    return 0 if URGENT.search(text) else 2 if LOW.search(text) else 1


# Escrita: chamada só pelo portão, depois da aprovação. Nada sai daqui; o worker envia.


def writable(name: str) -> Repository:
    found = repositories().filter(name__iexact=name).first()
    if found is None:
        raise Refused("Este repositório não está neste contexto.")
    if not found.can_write:
        raise Refused("A escrita neste repositório está desligada na tela do GitHub.")
    return found


def enqueue(context, arguments, purpose, title: str, body: str, number=None, find=writable) -> str:
    from apps.github.tasks import run

    try:
        repository = find(arguments["repositorio"])
        if repository.github_id != arguments["id"]:
            raise Refused("O repositório mudou desde o pedido.")
    except Refused as exc:
        return f"Nada foi enviado. {exc}"
    Submission.objects.create(
        owner_id=context.owner_id,
        context=context,
        repository=repository,
        repository_name=repository.name,
        purpose=purpose,
        number=number,
        title=title[:300],
        body=body,
        reference=arguments.get("referencia", ""),
    )
    transaction.on_commit(lambda: run.delay(str(context.owner_id)))  # sem esperar o minuto
    return "Na fila de envio. O resultado aparece na tela do GitHub e na Operação."


def queue_issue(context, arguments) -> str:
    return enqueue(context, arguments, Purpose.ISSUE, arguments["titulo"], arguments["texto"])


def queue_comment(context, arguments) -> str:
    number = arguments["numero"]
    title = f"Comentário em #{number}"
    return enqueue(context, arguments, Purpose.COMMENT, title, arguments["texto"], number)
