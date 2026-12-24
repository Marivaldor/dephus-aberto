"""Escritas aprovadas. "Enviando" é gravado antes da chamada. Se a confirmação não vier, a marca
do envio é procurada no GitHub, e só há repetição depois de duas buscas sem encontrá-la."""

import json
import time
from datetime import UTC, timedelta

from django.utils import timezone

from apps.audit.services import record
from apps.core.db import data_scope
from apps.github.client import Client, Failure, expect
from apps.github.models import Purpose, Status, Submission
from apps.github.services import CODE, finish, lock
from apps.notifications.models import Kind
from apps.notifications.services import notify
from apps.policy import gate

PER_CYCLE = 5
PACE = 1.0  # a documentação pede ao menos um segundo entre escritas
STALE = timedelta(minutes=2)
LOOKUPS = [60, 180]  # segundos até a primeira e a segunda busca da marca
MAX_ATTEMPTS = 5
MAX_PAGES = 5
MARGIN = timedelta(minutes=10)  # diferença tolerada entre os relógios


def _due(owner_id):
    found = Submission.objects.select_related("repository", "context").filter(owner_id=owner_id)
    return found.exclude(retry_at__gt=timezone.now()).order_by("created_at")


def _refusal(item: Submission) -> str:
    if item.repository is None:
        return "O repositório saiu do Dephus."
    if item.context.is_blocked:
        return "O contexto exige autorização formal."
    if not item.repository.can_write:
        return "A escrita neste repositório foi desligada."
    if item.purpose in CODE and not item.repository.can_push:
        return "O envio de código a este repositório foi desligado."
    return ""


def _claim(owner_id, mark) -> Submission | None:
    with data_scope(owner_id):
        lock(owner_id, mark)
        if gate.is_stopped(owner_id):
            return None
        for item in _due(owner_id).filter(status=Status.QUEUED):
            row = Submission.objects.filter(pk=item.pk)
            if reason := _refusal(item):
                finish(row, Status.CANCELLED, reason)
                continue
            now = timezone.now()
            item.attempts += 1
            row.update(status=Status.SENDING, attempts=item.attempts, sent_at=now, changed_at=now)
            return item
    return None


def same_repository(api: Client, repository) -> dict:
    """O nome pode ter passado para outro repositório. Quem identifica é o número."""
    found = expect(api.get(f"/repos/{repository.name}"), dict)
    if found.get("id") != repository.github_id:
        raise Failure("negado", "Este nome agora pertence a outro repositório.")
    return found


def _post(api: Client, item: Submission) -> dict:
    # A leitura vem antes: se ela falhar, sabemos que nada foi escrito.
    try:
        name = same_repository(api, item.repository)["full_name"]
    except Failure as exc:
        if exc.kind == "incerto":
            raise Failure("fora", str(exc)) from None
        raise
    if item.purpose == Purpose.BRANCH:
        return _push(api, name, item)
    if item.purpose == Purpose.PULL:
        order = json.loads(item.body)
        body = f"{order['texto']}\n\n{item.marker}"
        request = {"title": item.title, "head": order["ramo"], "base": order["base"], "body": body}
        return expect(api.post(f"/repos/{name}/pulls", request), dict)
    body = f"{item.body}\n\n{item.marker}"
    if item.purpose == Purpose.ISSUE:
        return expect(api.post(f"/repos/{name}/issues", {"title": item.title, "body": body}), dict)
    return expect(api.post(f"/repos/{name}/issues/{item.number}/comments", {"body": body}), dict)


def _push(api: Client, name: str, item: Submission) -> dict:
    """Árvore, commit e, por último, o ramo. Sem o ramo, os dois primeiros não aparecem para
    ninguém. Um ramo que já existe nunca é movido: criar de novo é recusado pelo GitHub."""
    order = json.loads(item.body)
    rows = [
        {"path": path, "mode": row["modo"], "type": "blob"}
        | ({"sha": None} if row["texto"] is None else {"content": row["texto"]})
        for path, row in order["arquivos"].items()
    ]
    base = order["base"]
    tree = expect(
        api.post(f"/repos/{name}/git/trees", {"base_tree": base["tree"], "tree": rows}), dict
    )
    request = {"message": order["mensagem"], "tree": tree["sha"], "parents": [base["commit"]]}
    commit = expect(api.post(f"/repos/{name}/git/commits", request), dict)
    request = {"ref": f"refs/heads/{order['ramo']}", "sha": commit["sha"]}
    api.post(f"/repos/{name}/git/refs", request)
    return _branch(name, order["ramo"])


def _branch(name: str, branch: str) -> dict:
    return {"html_url": f"https://github.com/{name}/tree/{branch}"}


def _sent(item: Submission, answer: dict) -> None:
    new = item.purpose in (Purpose.ISSUE, Purpose.PULL)
    number = answer.get("number") if new else item.number
    url = str(answer.get("html_url", ""))
    changes = {
        "number": number if isinstance(number, int) else None,
        "url": url[:300] if url.startswith("https://github.com/") else "",
    }
    finish(Submission.objects.filter(pk=item.pk), Status.SENT, **changes)
    record(
        "github.enviado",
        user_id=item.owner_id,
        context_id=item.context_id,
        target=str(item.pk),
        details={"tipo": item.purpose},
    )


def _later(item: Submission, status: Status, seconds: int, error="", **changes) -> None:
    now = timezone.now()
    Submission.objects.filter(pk=item.pk, finished_at=None).update(
        status=status,
        retry_at=now + timedelta(seconds=seconds),
        error=error,
        changed_at=now,
        **changes,
    )


def _give_up(item: Submission, status: Status, reason: str) -> None:
    """O dono já aprovou e conta com o envio: precisa saber que ele não aconteceu."""
    finish(Submission.objects.filter(pk=item.pk), status, reason[:300])
    notify(
        item.context,
        kind=Kind.ALERT,
        title=f"Envio ao GitHub: {status.label.lower()}",
        body=f"{item.title}, em {item.repository_name}. {reason}",
        source="github-envios",
        link="/github",
    )


def _failed(item: Submission, failure: Failure) -> None:
    """Chame no escopo do dono. Falha que vale para a conta inteira sobe para quem chamou."""
    if failure.kind == "incerto":
        _later(item, Status.VERIFYING, LOOKUPS[0], str(failure), lookups=0)
    elif failure.kind in ("fora", "ritmo", "chave") and item.attempts < MAX_ATTEMPTS:
        _later(item, Status.QUEUED, failure.wait or 15 * 2**item.attempts, str(failure))
    else:
        _give_up(item, Status.FAILED, str(failure))


def _find(api: Client, item: Submission) -> dict | None:
    name = same_repository(api, item.repository)["full_name"]
    if item.purpose == Purpose.BRANCH:
        try:
            api.get(f"/repos/{name}/git/ref/heads/{item.title}")
        except Failure as exc:
            if exc.kind == "negado":  # o repositório acabou de responder: é o ramo que não existe
                return None
            raise
        return _branch(name, item.title)
    if item.purpose == Purpose.PULL:
        head = f"{name.partition('/')[0]}:{json.loads(item.body)['ramo']}"
        rows = expect(api.get(f"/repos/{name}/pulls", head=head, state="all"), list)
        return next((r for r in rows if item.marker in str(r.get("body"))), None)
    since = f"{item.sent_at.astimezone(UTC) - MARGIN:%Y-%m-%dT%H:%M:%SZ}"
    if item.purpose == Purpose.ISSUE:
        rows, cut = api.pages(
            f"/repos/{name}/issues",
            MAX_PAGES,
            state="all",
            since=since,
            sort="created",
            direction="desc",
        )
    else:
        path = f"/repos/{name}/issues/{item.number}/comments"
        rows, cut = api.pages(path, MAX_PAGES, since=since)
    for row in rows:
        if isinstance(row, dict) and item.marker in str(row.get("body")):
            return row
    if cut:
        raise Failure("recusado", "Há registros demais para conferir se o envio chegou.")
    return None


def _verify(owner_id, mark, api: Client, item: Submission) -> None:
    try:
        found = _find(api, item)
    except Failure as exc:
        with data_scope(owner_id):
            if exc.kind in ("negado", "recusado"):
                _give_up(item, Status.UNCERTAIN, f"{exc} Confira no GitHub antes de repetir.")
                return
            _later(item, Status.VERIFYING, exc.wait or 60, str(exc))
        raise
    with data_scope(owner_id):
        lock(owner_id, mark)
        missed = item.lookups + 1
        if found:
            _sent(item, found)
        elif missed < len(LOOKUPS):
            _later(item, Status.VERIFYING, LOOKUPS[missed], item.error, lookups=missed)
        elif item.attempts >= MAX_ATTEMPTS:
            _give_up(item, Status.FAILED, "O GitHub não recebeu depois de várias tentativas.")
        else:
            _later(item, Status.QUEUED, 0, "Não chegou ao GitHub. Nova tentativa.", lookups=0)


def run(owner_id, mark, api: Client) -> None:
    with data_scope(owner_id):
        lock(owner_id, mark)
        now = timezone.now()
        lost = Submission.objects.filter(
            owner_id=owner_id, status=Status.SENDING, changed_at__lt=now - STALE
        )
        lost.update(status=Status.VERIFYING, lookups=0, retry_at=None, changed_at=now)
        doubtful = []
        for item in _due(owner_id).filter(status=Status.VERIFYING)[:PER_CYCLE]:
            if item.repository is None or item.context.is_blocked:
                _give_up(item, Status.UNCERTAIN, f"{_refusal(item)} Confira no GitHub.")
            else:
                doubtful.append(item)
    for item in doubtful:
        _verify(owner_id, mark, api, item)
    for turn in range(PER_CYCLE):
        item = _claim(owner_id, mark)
        if item is None:
            return
        if turn:
            time.sleep(PACE)
        try:
            answer = _post(api, item)
        except Failure as exc:
            with data_scope(owner_id):
                _failed(item, exc)
            if exc.kind in ("chave", "ritmo", "fora"):
                raise
            continue
        with data_scope(owner_id):
            _sent(item, answer)
