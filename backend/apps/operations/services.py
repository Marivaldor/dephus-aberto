from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db.models import Count, Sum
from django.utils import timezone

from apps.ai.models import UsageRecord
from apps.audit.models import AuditEvent
from apps.automations.models import Run, RunStatus
from apps.automations.services import cancel_retries
from apps.chat import stream
from apps.chat.models import ACTIVE as CHAT_ACTIVE
from apps.chat.models import Message
from apps.coding import services as coding
from apps.coding.models import Fix
from apps.gcalendar.models import Submission as CalendarSubmission
from apps.gcalendar.services import cancel as cancel_event
from apps.github.models import Submission
from apps.github.services import cancel as cancel_submission
from apps.mcp.models import Call as McpCall
from apps.mcp.services import cancel as cancel_mcp
from apps.meetings import services as meetings
from apps.meetings.models import Meeting
from apps.notion.models import Submission as PageSubmission
from apps.notion.services import cancel as cancel_page
from apps.operations.readers import ACTIVE, LIMIT, PAUSED, READERS, STOPPING, WAITING, Work
from apps.policy import gate
from apps.policy.models import ActionRequest
from apps.research import services as research
from apps.research.models import Event, Research
from apps.skills import services as skills
from apps.skills.models import SkillVersion
from apps.telegram.models import Delivery
from apps.telegram.services import cancel as cancel_delivery

PULSE = "operacao:sinal"
OPEN = (ACTIVE, STOPPING, WAITING, PAUSED)


class Refused(Exception):
    """O texto é mostrado ao dono."""


def listing(*, days: int, context: str, kind: str, project: str, state: str) -> list[dict]:
    """Trabalhos do período. Os que ainda não terminaram aparecem mesmo se forem mais antigos."""
    since = timezone.now() - timedelta(days=days)
    works: list[Work] = []
    for name, reader in READERS.items():
        if kind and kind != name:
            continue
        rows = reader.rows()
        if context:
            rows = rows.filter(context__slug=context)
        if project:
            if name != "pesquisa":
                continue  # só pesquisas são ligadas a um plano hoje
            rows = rows.filter(plan=project)
        recent = [reader.read(row) for row in rows.order_by(f"-{reader.since}")[:LIMIT]]
        works += [w for w in recent if w.state in OPEN or (w.finished_at or w.started_at) >= since]
    if state == "abertas":
        works = [w for w in works if w.state in OPEN]
    elif state:
        works = [w for w in works if w.state == state]
    works.sort(key=lambda w: (w.state not in OPEN, -(w.started_at.timestamp())))
    costs = _costs([w.id for w in works])
    return [_line(work, costs) for work in works]


def _costs(ids) -> dict:
    rows = UsageRecord.objects.filter(reference__in=ids).values("reference")
    found = rows.annotate(cost=Sum("cost_usd"), calls=Count("id")).order_by()
    return {row["reference"]: row for row in found}


def _line(work: Work, costs: dict) -> dict:
    spent = costs.get(work.id, {"cost": Decimal(0), "calls": 0})
    end = work.finished_at
    if end is None and work.state in (ACTIVE, STOPPING):
        end = timezone.now()
    return {
        "kind": work.kind,
        "kind_label": READERS[work.kind].label,
        "id": work.id,
        "title": work.title,
        "context": work.context.slug,
        "context_name": work.context.name,
        "agent": work.agent,
        "project": work.project and {"id": work.project.pk, "title": work.project.title},
        "state": work.state,
        "status": work.status,
        "step": work.step,
        "result": work.result,
        "started_at": work.started_at,
        "finished_at": work.finished_at,
        "seconds": end and max(0, int((end - work.started_at).total_seconds())),
        "cost_usd": spent["cost"],
        "calls": spent["calls"],
        "can": work.can,
        "href": work.href,
    }


def find(kind: str, pk, lock: bool = False):
    if kind not in READERS:
        return None
    rows = READERS[kind].rows()
    if lock:
        rows = rows.select_for_update(of=["self"])
    return rows.filter(pk=pk).first()


def detail(kind: str, row) -> dict:
    work = READERS[kind].read(row)
    calls = UsageRecord.objects.filter(reference=work.id).order_by("created_at")
    if kind == "pesquisa":  # o histórico próprio já conta o mesmo que a auditoria, com detalhe
        found = Event.objects.filter(research=work.id)
        events = [{"at": e.created_at, "text": e.text, "audit": False} for e in found]
    else:
        found = AuditEvent.objects.filter(target=str(work.id)).order_by("created_at")[:100]
        events = [{"at": e.created_at, "text": e.action, "audit": True} for e in found]
    return {
        **_line(work, _costs([work.id])),
        "steps": work.steps,
        "events": events,
        "ai_calls": [
            {
                "at": call.created_at,
                "task": call.task,
                "model": call.model,
                "tokens": call.input_tokens + call.output_tokens,
                "cost_usd": call.cost_usd,
                "failure": call.failure,
            }
            for call in calls[:100]
        ],
    }


def pulse() -> None:
    cache.set(PULSE, timezone.now(), 3600)


def health(owner_id) -> dict:
    try:
        queue = stream.client().llen("celery")
    except stream.redis.RedisError:
        queue = None
    return {"stopped": gate.is_stopped(owner_id), "queue": queue, "worker_seen": cache.get(PULSE)}


def _research(command):
    def run(row: Research, http) -> None:
        try:
            command(row, http)
        except research.Refused as exc:
            raise Refused(str(exc)) from exc

    return run


def _meeting(row: Meeting, http) -> None:
    try:
        meetings.cancel(row, http)
    except meetings.Refused as exc:
        raise Refused(str(exc)) from exc


def _fix(row: Fix, http) -> None:
    try:
        coding.cancel(row, http)
    except coding.Refused as exc:
        raise Refused(str(exc)) from exc


def _reply(row: Message, http) -> None:
    if row.status not in CHAT_ACTIVE:
        raise Refused("Esta resposta já terminou.")
    stream.request_stop(row.pk)


def _run(row: Run, http) -> None:
    if row.status != RunStatus.RETRY:
        raise Refused("Esta execução já terminou.")
    cancel_retries(Run.objects.filter(pk=row.pk), "Cancelada por você.")


def _action(row: ActionRequest, http) -> None:
    try:
        gate.reject(row, http)
    except gate.Refused as exc:
        raise Refused(str(exc)) from exc


def _test(row: SkillVersion, http) -> None:
    if not skills.test_again(row):
        raise Refused("Só uma versão reprovada pode ser testada de novo.")


def _delivery(row: Delivery, http) -> None:
    if not cancel_delivery(row):
        raise Refused("Este envio já saiu ou já terminou.")


def _calendar_submission(row: CalendarSubmission, http) -> None:
    if not cancel_event(row):
        raise Refused("Este envio já saiu ou já terminou.")


def _page_submission(row: PageSubmission, http) -> None:
    if not cancel_page(row):
        raise Refused("Este envio já saiu ou já terminou.")


def _mcp_call(row: McpCall, http) -> None:
    if not cancel_mcp(row):
        raise Refused("Este uso já saiu ou já terminou.")


def _submission(row: Submission, http) -> None:
    if not cancel_submission(row):
        raise Refused("Este envio já saiu ou já terminou.")


COMMANDS = {
    ("pesquisa", "pausar"): _research(research.pause),
    ("pesquisa", "retomar"): _research(lambda row, http: research.resume(row, None, None, http)),
    ("pesquisa", "tentar"): _research(lambda row, http: research.resume(row, None, None, http)),
    ("pesquisa", "cancelar"): _research(research.cancel),
    ("reuniao", "cancelar"): _meeting,
    ("correcao", "cancelar"): _fix,
    ("chat", "cancelar"): _reply,
    ("automacao", "cancelar"): _run,
    ("acao", "cancelar"): _action,
    ("teste-de-skill", "tentar"): _test,
    ("telegram", "cancelar"): _delivery,
    ("github", "cancelar"): _submission,
    ("google-agenda", "cancelar"): _calendar_submission,
    ("notion", "cancelar"): _page_submission,
    ("mcp", "cancelar"): _mcp_call,
}
