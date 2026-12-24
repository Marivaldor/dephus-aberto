"""Páginas aprovadas. "Enviando" é gravado antes da chamada. Se a confirmação não vier, a referência
do envio é procurada no Notion, e só há repetição depois de duas buscas sem encontrá-la."""

from datetime import UTC, timedelta

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.services import record
from apps.core.db import data_scope
from apps.notifications.models import Kind as NoticeKind
from apps.notifications.services import notify
from apps.notion import content
from apps.notion.client import Client, Failure
from apps.notion.models import Status, Submission
from apps.notion.services import finish, lock, root, target
from apps.policy import gate

PER_CYCLE = 5
STALE = timedelta(minutes=3)  # mais que o tempo máximo de uma chamada
LOOKUPS = [60, 180]  # segundos até a primeira e a segunda busca
MAX_ATTEMPTS = 5
MAX_PAGES = 10
MAX_CANDIDATES = 10
MARGIN = timedelta(minutes=10)  # diferença tolerada entre os relógios


def link(value) -> str:
    text = str(value or "")
    good = text.startswith(("https://www.notion.so/", "https://app.notion.com/"))
    return text if good and len(text) <= 2000 else ""


def _due(owner_id):
    found = Submission.objects.select_related("source", "context").filter(owner_id=owner_id)
    return found.exclude(retry_at__gt=timezone.now()).order_by("created_at")


def _refusal(item: Submission) -> str:
    if item.source is None:
        return "A página de destino saiu do Dephus."
    if item.context.is_blocked:
        return "O contexto exige autorização formal."
    if not item.source.can_write:
        return "A escrita nesta página foi desligada."
    page = root(item.source)
    return "" if page and target(page) else "O destino não aceita páginas novas."


def _claim(owner_id, mark) -> tuple[Submission, dict] | None:
    with data_scope(owner_id):
        lock(owner_id, mark)
        if gate.is_stopped(owner_id):
            return None
        for item in _due(owner_id).filter(status=Status.QUEUED):
            row = Submission.objects.filter(pk=item.pk)
            if reason := _refusal(item):
                _give_up(item, Status.CANCELLED, reason)
                continue
            now = timezone.now()
            item.attempts += 1
            row.update(status=Status.SENDING, attempts=item.attempts, sent_at=now, changed_at=now)
            return item, target(root(item.source))
    return None


def _create(api: Client, item: Submission, parent: dict) -> dict:
    note = f"Criada pelo Dephus após aprovação. Referência: {item.marker}"
    text = content.harmless(item.body)
    return api.create(parent, item.title, f"{text}\n\n---\n\n{note}".strip())


def _sent(item: Submission, answer: dict) -> None:
    finish(Submission.objects.filter(pk=item.pk), Status.SENT, url=link(answer.get("url")))
    if item.source_id:  # aparece já na cópia
        item.source.pages.filter(parent=None).update(next_at=timezone.now(), edited_at=None)
    record(
        "notion.pagina_criada",
        user_id=item.owner_id,
        context_id=item.context_id,
        target=str(item.pk),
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
    """O dono já aprovou e conta com a página: precisa saber que ela não foi criada."""
    finish(Submission.objects.filter(pk=item.pk), status, reason[:300])
    notify(
        item.context,
        kind=NoticeKind.ALERT,
        title=f"Página no Notion: {status.label.lower()}",
        body=f"{item.title}, em {item.source_name}. {reason}",
        source="notion-envios",
        link="/notion",
    )


def _failed(item: Submission, failure: Failure) -> None:
    """Chame no escopo do dono. Falha que vale para a conta inteira sobe para quem chamou."""
    if failure.kind == "incerto":
        _later(item, Status.VERIFYING, LOOKUPS[0], str(failure), lookups=0)
    elif failure.kind in ("fora", "ritmo", "chave") and item.attempts < MAX_ATTEMPTS:
        _later(item, Status.QUEUED, failure.wait or 15 * 2**item.attempts, str(failure))
    elif failure.kind == "negado":
        reason = "O Notion não permitiu. A conexão precisa da permissão de inserir conteúdo."
        _give_up(item, Status.FAILED, reason)
    else:
        _give_up(item, Status.FAILED, str(failure))


def _find(api: Client, item: Submission, parent: dict) -> dict | None:
    """Páginas do destino com o mesmo título, criadas depois do envio, e só então o texto delas."""
    since = item.sent_at.astimezone(UTC) - MARGIN
    if "page_id" in parent:
        rows, cut = api.children(parent["page_id"], MAX_PAGES)
        named = [r for r in rows if (r.get("child_page") or {}).get("title") == item.title]
    else:
        stamp = f"{since:%Y-%m-%dT%H:%M:%SZ}"
        rows, cut = api.rows(parent["data_source_id"], MAX_PAGES, since=stamp)
        named = [r for r in rows if content.title(r) == item.title]
    recent = []
    for row in named:
        created = parse_datetime(str(row.get("created_time") or ""))
        if created and created >= since:
            recent.append(content.key(row.get("id")))
    for key in recent[:MAX_CANDIDATES]:
        if item.marker in api.markdown(key)["markdown"]:
            return api.page(key)
    if cut or len(recent) > MAX_CANDIDATES:
        raise Failure("recusado", "Há páginas demais para conferir se o envio chegou.")
    return None


def _verify(owner_id, mark, api: Client, item: Submission, parent: dict) -> None:
    try:
        found = _find(api, item, parent)
    except Failure as exc:
        with data_scope(owner_id):
            lock(owner_id, mark)
            if exc.kind in ("negado", "recusado"):
                _give_up(item, Status.UNCERTAIN, f"{exc} Confira no Notion antes de repetir.")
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
            _give_up(item, Status.FAILED, "O Notion não recebeu depois de várias tentativas.")
        else:
            _later(item, Status.QUEUED, 0, "Não chegou ao Notion. Nova tentativa.", lookups=0)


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
            page = item.source and root(item.source)
            if item.context.is_blocked or not page or not target(page):
                reason = _refusal(item) or "O destino mudou."
                _give_up(item, Status.UNCERTAIN, f"{reason} Confira no Notion.")
            else:
                doubtful.append((item, target(page)))
    for item, parent in doubtful:
        _verify(owner_id, mark, api, item, parent)
    for _ in range(PER_CYCLE):
        claimed = _claim(owner_id, mark)
        if claimed is None:
            return
        item, parent = claimed
        try:
            answer = _create(api, item, parent)
        except Failure as exc:
            with data_scope(owner_id):
                _failed(item, exc)
            if exc.kind in ("chave", "ritmo", "fora"):
                raise
            continue
        with data_scope(owner_id):
            _sent(item, answer)
