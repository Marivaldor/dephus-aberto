"""Leitura periódica. As chamadas acontecem fora de transação, e cada gravação confere antes se a
conexão e o repositório ainda são os mesmos."""

import logging
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from time import monotonic

from django.core.cache import cache
from django.db.models import F, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.crypto import decrypt
from apps.core.db import data_scope
from apps.github import outbox
from apps.github.client import Client, Failure, expect
from apps.github.models import (
    Check,
    Connection,
    Item,
    Kind,
    Repository,
    Result,
    State,
    Status,
    Submission,
)
from apps.github.services import Gone, drop_submissions, forget, lock, prune
from apps.policy import gate

logger = logging.getLogger(__name__)

EVERY = timedelta(minutes=5)
FULL_EVERY = timedelta(hours=24)
LIST_EVERY = timedelta(hours=24)
MARGIN = timedelta(minutes=10)  # diferença tolerada entre os relógios
RECENT = timedelta(days=30)  # execuções mais antigas não dizem como o projeto está hoje
BUDGET = 90  # segundos por rodada; o que faltar fica para a próxima
LOCK = 300
MAX_PAGES = 5
PASSED = {"success", "neutral", "skipped"}
FAILED = {"failure", "timed_out"}


def _moment(value) -> datetime:
    found = parse_datetime(value) if isinstance(value, str) else None
    if found is None or timezone.is_naive(found):
        raise Failure("incerto", "O GitHub devolveu uma data inválida.")
    return found


def _login(person) -> str:
    return str(person.get("login", ""))[:100] if isinstance(person, dict) else ""


def _text(value, size: int) -> str:
    return " ".join(str(value or "").replace("\0", "").split())[:size]


@contextmanager
def _shape():
    """Resposta fora do formato documentado conta como falha do GitHub, não como erro daqui."""
    try:
        yield
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise Failure("incerto", "O GitHub devolveu uma resposta inesperada.") from exc


# Conta e lista de repositórios


def _check(owner_id, mark, api: Client) -> None:
    account = expect(api.get("/user"), dict)
    rows, _ = api.pages("/user/repos", MAX_PAGES, sort="full_name")
    with _shape():
        number = account["id"]
        available = [
            {"id": r["id"], "name": _text(r["full_name"], 200), "private": bool(r.get("private"))}
            for r in rows
            if not r.get("archived")
        ]
    with data_scope(owner_id):
        connection = lock(owner_id, mark)
        if connection.account_id not in (None, number):
            forget(Repository.objects.filter(owner_id=owner_id), "A conta do GitHub mudou.")
        if connection.state == State.CHECKING:
            connection.connected_at = timezone.now()
            record("github.conectado", user_id=owner_id)
        connection.state = State.CONNECTED
        connection.account_id, connection.login = number, _login(account)
        connection.available, connection.listed_at = available, timezone.now()
        connection.save()


# Leitura de um repositório


def _item(row: dict, login: str, kind: Kind) -> dict:
    labels = row.get("labels") or []
    names = [name.get("name") if isinstance(name, dict) else name for name in labels]
    asked = row.get("requested_reviewers") or []
    return {
        "number": int(row["number"]),
        "kind": kind,
        "title": _text(row.get("title"), 300),
        "author": _login(row.get("user")),
        "labels": [_text(name, 60) for name in names[:20] if name],
        "mine": _login(row.get("user")) == login,
        "assigned": login in map(_login, row.get("assignees") or []),
        "review": login in map(_login, asked),
        "draft": bool(row.get("draft")),
        "created_at": _moment(row.get("created_at")),
        "updated_at": _moment(row.get("updated_at")),
    }


def _result(run: dict) -> Result:
    conclusion = run.get("conclusion")
    if conclusion in FAILED:
        return Result.FAILED
    if conclusion in PASSED:
        return Result.PASSED
    return Result.OTHER if run.get("status") == "completed" else Result.RUNNING


class _Reading:
    """Tudo o que uma rodada leu de um repositório, conferido e ainda sem gravar. Uma
    parte sem permissão vira lacuna declarada e não impede as outras."""

    def __init__(self, api: Client, repository: Repository, login: str):
        self.api, self.repository, self.login = api, repository, login
        self.started = timezone.now()
        self.gaps: list[str] = []
        self.about = outbox.same_repository(api, repository)
        self.path = f"/repos/{self.about['full_name']}"
        self.branch = _text(self.about.get("default_branch"), 255)
        self.full = (
            repository.since is None
            or repository.full_at is None
            or repository.full_at < self.started - FULL_EVERY
        )
        self.since = self.started - MARGIN
        self.closed: list[int] = []
        self.heads: dict[str, int] = {}
        self.issues = self._part("as issues", self._issues) if self.about["has_issues"] else []
        self.pulls = self._part("os pull requests", self._pulls)
        self.runs = self._part("os resultados do Actions", self._runs)

    def _part(self, name: str, read):
        try:
            return read()
        except Failure as exc:
            if exc.kind != "negado":
                raise
            self.gaps.append(f"O token não permite ler {name}.")
            return None

    def _issues(self) -> list[dict]:
        options = {"state": "open", "sort": "updated", "direction": "desc"}
        if not self.full:
            since = self.repository.since.astimezone(UTC)
            options = {"state": "all", "sort": "updated", "direction": "asc"}
            options["since"] = f"{since:%Y-%m-%dT%H:%M:%SZ}"
        rows, cut = self.api.pages(f"{self.path}/issues", MAX_PAGES, **options)
        if cut and self.full:
            self.gaps.append(f"Há issues demais: só as {len(rows)} mais recentes foram lidas.")
            self.since = None  # lista incompleta: a próxima leitura começa de novo
        elif cut:  # continua daqui na próxima rodada
            self.since = _moment(rows[-1].get("updated_at"))
        rows = [row for row in rows if "pull_request" not in row]
        self.closed = [row["number"] for row in rows if row.get("state") != "open"]
        return [_item(r, self.login, Kind.ISSUE) for r in rows if r.get("state") == "open"]

    def _pulls(self) -> list[dict]:
        rows, cut = self.api.pages(
            f"{self.path}/pulls", MAX_PAGES, state="open", sort="updated", direction="desc"
        )
        if cut:
            self.gaps.append(f"Há pull requests demais: só os {len(rows)} mais recentes.")
        self.heads = {row["head"]["sha"]: row["number"] for row in rows}
        return [_item(row, self.login, Kind.PULL) for row in rows]

    def _runs(self) -> list[tuple[int | None, dict]]:
        """A última execução de cada fluxo, com o número do pull request ou None no principal."""
        limits = {"per_page": 100, "exclude_pull_requests": "true"}
        path = f"{self.path}/actions/runs"
        main = expect(self.api.get(path, branch=self.branch, **limits), dict)
        latest: dict = {}
        for run in main.get("workflow_runs", []):
            # Um fork pode ter um ramo com o mesmo nome do principal.
            if (
                run.get("head_repository_id", self.repository.github_id)
                == self.repository.github_id
            ):
                self._keep(latest, None, run)
        if self.heads:
            recent = expect(self.api.get(path, **limits), dict)
            for run in recent.get("workflow_runs", []):
                if number := self.heads.get(run.get("head_sha")):
                    self._keep(latest, number, run)
        return [
            (
                number,
                {
                    "run_id": int(run["id"]),
                    "workflow": _text(run.get("name") or "Fluxo sem nome", 200),
                    "branch": _text(run.get("head_branch"), 255),
                    "result": _result(run),
                    "updated_at": _moment(run.get("updated_at")),
                },
            )
            for (number, _), run in latest.items()
        ]

    def _keep(self, latest: dict, number, run: dict) -> None:
        if _moment(run.get("updated_at")) < self.started - RECENT:
            return
        key = number, run["workflow_id"]
        if key not in latest or run["run_number"] > latest[key]["run_number"]:
            latest[key] = run

    def save(self, repository: Repository) -> None:
        self._save_issues(repository)
        self._save_pulls(repository)
        self._save_runs(repository)
        repository.name = _text(self.about["full_name"], 200)
        repository.private = bool(self.about.get("private"))
        repository.default_branch, repository.gaps = self.branch, self.gaps
        repository.since = None if self.issues is None else self.since
        if self.full:
            repository.full_at = self.started
        repository.synced_at, repository.next_at = self.started, self.started + EVERY
        repository.failures, repository.error = 0, ""
        repository.save()

    def _save_issues(self, repository) -> None:
        stored = repository.items.filter(kind=Kind.ISSUE)
        if self.issues is None:
            stored.delete()
        elif self.full:
            stored.exclude(number__in=[row["number"] for row in self.issues]).delete()
        else:
            stored.filter(number__in=self.closed).delete()
        self._store(repository, self.issues)

    def _save_pulls(self, repository) -> None:
        opened = [row["number"] for row in self.pulls or []]
        repository.items.filter(kind=Kind.PULL).exclude(number__in=opened).delete()
        self._store(repository, self.pulls)

    def _store(self, repository, rows: list[dict] | None) -> None:
        scope = {"owner_id": repository.owner_id, "context_id": repository.context_id}
        for row in rows or []:
            Item.objects.update_or_create(
                repository=repository,
                number=row["number"],
                defaults=row,
                create_defaults=row | scope,
            )

    def _save_runs(self, repository) -> None:
        repository.checks.all().delete()
        items = {i.number: i for i in repository.items.filter(kind=Kind.PULL)}
        Check.objects.bulk_create(
            Check(
                owner_id=repository.owner_id,
                context_id=repository.context_id,
                repository=repository,
                item=items.get(number),
                **values,
            )
            for number, values in self.runs or []
        )


def _sync(owner_id, mark, api: Client, repository: Repository, login: str) -> None:
    try:
        with _shape():
            reading, failure = _Reading(api, repository, login), None
    except Failure as exc:
        reading, failure = None, exc
    with data_scope(owner_id):
        lock(owner_id, mark)
        current = Repository.objects.select_for_update(of=["self"]).filter(pk=repository.pk).first()
        if current is None:
            return
        if reading:
            reading.save(current)
            return
        if failure.kind == "negado":  # perdeu o acesso: a cópia não pode continuar aqui
            current.items.all().delete()
            current.checks.all().delete()
            current.since = None
        if failure.kind not in ("chave", "ritmo"):
            current.failures = min(current.failures + 1, 10)
            current.error = str(failure)
            wait = min(3600, 60 * 2**current.failures)
            current.next_at = timezone.now() + timedelta(seconds=wait)
        current.save()
    if failure.kind in ("chave", "ritmo", "fora"):
        raise failure


def _next(owner_id, mark) -> Repository | None:
    with data_scope(owner_id):
        lock(owner_id, mark)
        if gate.is_stopped(owner_id):
            return None
        blocked = [c.pk for c in Context.objects.filter(owner_id=owner_id) if c.is_blocked]
        waiting = Repository.objects.filter(owner_id=owner_id).exclude(context__in=blocked)
        due = waiting.filter(Q(next_at=None) | Q(next_at__lte=timezone.now()))
        return due.order_by(F("next_at").asc(nulls_first=True), "created_at").first()


def _cycle(owner_id, mark, api: Client, connection: Connection) -> None:
    started = monotonic()
    listed = connection.listed_at
    if connection.state == State.CHECKING or listed is None or listed < timezone.now() - LIST_EVERY:
        _check(owner_id, mark, api)
        with data_scope(owner_id):
            connection = lock(owner_id, mark)
    outbox.run(owner_id, mark, api)
    seen = set()
    while monotonic() - started < BUDGET:
        repository = _next(owner_id, mark)
        if repository is None or repository.pk in seen:
            break
        seen.add(repository.pk)
        _sync(owner_id, mark, api, repository, connection.login)
    if connection.failures or connection.error:
        with data_scope(owner_id):
            connection = lock(owner_id, mark)
            connection.failures, connection.error, connection.retry_at = 0, "", None
            connection.save()


def _keep_failure(owner_id, mark, failure: Failure) -> None:
    with data_scope(owner_id):
        connection = lock(owner_id, mark)
        connection.error = str(failure)
        if failure.kind == "chave":
            connection.state = State.BLOCKED
            record("github.token_recusado", user_id=owner_id)
        else:
            if failure.kind != "ritmo":  # a pausa pedida não é defeito
                connection.failures = min(connection.failures + 1, 10)
            wait = failure.wait or min(900, 30 * 2**connection.failures)
            connection.retry_at = timezone.now() + timedelta(seconds=wait)
        connection.save()


def _start(owner_id) -> Connection | None:
    with data_scope(owner_id):
        prune(owner_id)
        connection = Connection.objects.filter(owner_id=owner_id).first()
        if connection is None or not connection.token:
            return None
        if gate.is_stopped(owner_id):
            waiting = Submission.objects.filter(owner_id=owner_id, status=Status.QUEUED)
            drop_submissions(waiting, "Cancelada pela parada geral.")
            return None
        if connection.state not in (State.CHECKING, State.CONNECTED):
            return None
        if connection.retry_at and connection.retry_at > timezone.now():
            return None
        return connection


def run(owner_id) -> None:
    """Uma rodada. Duas ao mesmo tempo só gastariam consultas, então a segunda desiste."""
    key = f"github:rodada:{owner_id}"
    if not cache.add(key, "1", LOCK):
        return
    try:
        connection = _start(owner_id)
        if connection is None:
            return
        mark = connection.token
        try:
            _cycle(owner_id, mark, Client(decrypt(mark)), connection)
        except Failure as exc:
            _keep_failure(owner_id, mark, exc)
    except Gone:
        logger.info("A conexão com o GitHub mudou durante a rodada.")
    finally:
        cache.delete(key)
