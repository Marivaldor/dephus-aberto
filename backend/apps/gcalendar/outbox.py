"""Compromissos aprovados. "Enviando" é gravado antes da chamada, e o código do compromisso é sempre
o mesmo. Se a confirmação não vier, ele é procurado no Google antes de qualquer repetição. O Google
não garante recusar um código repetido, então a busca vem primeiro."""

from datetime import timedelta

from django.utils import timezone

from apps.audit.services import record
from apps.core.db import data_scope
from apps.gcalendar.client import Client, Failure
from apps.gcalendar.models import Status, Submission
from apps.gcalendar.services import finish, lock, mine
from apps.notifications.models import Kind
from apps.notifications.services import notify
from apps.policy import gate

PER_CYCLE = 5
STALE = timedelta(minutes=2)
LOOKUP = 60  # segundos até procurar um compromisso sem confirmação
MAX_ATTEMPTS = 5
LINKS = ("https://www.google.com/calendar/", "https://calendar.google.com/")


def link(value) -> str:
    text = str(value or "")
    return text if text.startswith(LINKS) and len(text) <= 2000 else ""


def _due(owner_id):
    found = Submission.objects.select_related("calendar", "context").filter(owner_id=owner_id)
    return found.exclude(retry_at__gt=timezone.now()).order_by("created_at")


def _refusal(item: Submission) -> str:
    if item.calendar is None:
        return "O calendário saiu do Dephus."
    if item.context.is_blocked:
        return "O contexto exige autorização formal."
    if not item.calendar.can_write:
        return "A escrita neste calendário foi desligada."
    return "O horário já passou." if item.ends_at <= timezone.now() else ""


def _claim(owner_id, mark) -> Submission | None:
    with data_scope(owner_id):
        lock(owner_id, mark)
        if gate.is_stopped(owner_id):
            return None
        for item in _due(owner_id).filter(status=Status.QUEUED):
            if reason := _refusal(item):
                _give_up(item, reason, Status.CANCELLED)
                continue
            now = timezone.now()
            item.attempts += 1
            Submission.objects.filter(pk=item.pk).update(
                status=Status.SENDING, attempts=item.attempts, changed_at=now
            )
            return item
    return None


def _insert(api: Client, item: Submission) -> dict:
    body = {
        "id": item.event_id,
        "summary": item.title,
        "location": item.location,
        "start": {"dateTime": item.starts_at.isoformat()},
        "end": {"dateTime": item.ends_at.isoformat()},
    }
    try:
        return api.insert(item.calendar.external_id, body)
    except Failure as exc:
        if exc.kind != "repetido":
            raise
    item.doubtful = True  # já está lá: só falta ler o endereço dele
    return api.event(item.calendar.external_id, item.event_id)


def _sent(item: Submission, answer: dict) -> None:
    gone = "Criado e depois apagado no Google." if answer.get("status") == "cancelled" else ""
    rows = Submission.objects.filter(pk=item.pk)
    finish(rows, Status.SENT, gone, url=link(answer.get("htmlLink")))
    mine(item.owner_id).filter(pk=item.calendar_id).update(next_at=None)  # aparece já na agenda
    record(
        "google_agenda.criado",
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


def _give_up(item: Submission, reason: str, status: Status = Status.FAILED) -> None:
    """O dono já aprovou e conta com o compromisso: precisa saber que ele não foi criado."""
    if item.doubtful:
        status, reason = Status.UNCERTAIN, f"{reason} Confira no Google se foi criado."
    finish(Submission.objects.filter(pk=item.pk), status, reason[:300])
    notify(
        item.context,
        kind=Kind.ALERT,
        title=f"Compromisso no Google: {status.label.lower()}",
        body=f"{item.title}, em {item.calendar_name}. {reason}",
        source="google-agenda-envios",
        link="/agenda/calendarios",
    )


def _failed(item: Submission, failure: Failure) -> None:
    if failure.kind == "incerto":
        _later(item, Status.VERIFYING, LOOKUP, str(failure), doubtful=True)
    elif failure.kind in ("fora", "ritmo", "chave") and item.attempts < MAX_ATTEMPTS:
        wait = failure.wait or 15 * 2**item.attempts
        _later(item, Status.QUEUED, wait, str(failure), doubtful=item.doubtful)
    else:
        _give_up(item, str(failure))


def _verify(owner_id, mark, api: Client, item: Submission) -> None:
    try:
        found = api.event(item.calendar.external_id, item.event_id)
    except Failure as exc:
        with data_scope(owner_id):
            lock(owner_id, mark)
            if exc.kind != "negado":
                _later(item, Status.VERIFYING, exc.wait or LOOKUP, str(exc))
            elif item.attempts >= MAX_ATTEMPTS:
                _give_up(item, "O Google não recebeu depois de várias tentativas.")
            else:
                _later(item, Status.QUEUED, 0, "Não chegou ao Google. Nova tentativa.")
        if exc.kind != "negado":
            raise
        return
    with data_scope(owner_id):
        lock(owner_id, mark)
        _sent(item, found)


def run(owner_id, mark, api: Client) -> None:
    with data_scope(owner_id):
        lock(owner_id, mark)
        now = timezone.now()
        Submission.objects.filter(
            owner_id=owner_id, status=Status.SENDING, changed_at__lt=now - STALE
        ).update(status=Status.VERIFYING, doubtful=True, retry_at=None, changed_at=now)
        waiting = []
        for item in _due(owner_id).filter(status=Status.VERIFYING)[:PER_CYCLE]:
            if item.calendar is None or item.context.is_blocked:
                _give_up(item, _refusal(item))
            else:
                waiting.append(item)
    for item in waiting:
        _verify(owner_id, mark, api, item)
    for _ in range(PER_CYCLE):
        item = _claim(owner_id, mark)
        if item is None:
            return
        try:
            answer = _insert(api, item)
        except Failure as exc:
            with data_scope(owner_id):
                _failed(item, exc)
            if exc.kind in ("chave", "ritmo", "fora"):
                raise
            continue
        with data_scope(owner_id):
            _sent(item, answer)
