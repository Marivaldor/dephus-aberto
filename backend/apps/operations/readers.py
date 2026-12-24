"""Uma visão única dos trabalhos de cada módulo. Só lê: nada é copiado para outra tabela, então
a central mostra sempre o mesmo que a tela de origem, em qualquer aparelho."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from apps.automations.models import Run, RunStatus
from apps.chat import stream
from apps.chat.models import ACTIVE as CHAT_ACTIVE
from apps.chat.models import Message, Role
from apps.chat.models import Status as ChatStatus
from apps.chat.services import fail_if_lost
from apps.coding.models import ACTIVE as FIX_ACTIVE
from apps.coding.models import Status as FixStatus
from apps.coding.models import visible as fixes
from apps.gcalendar.models import Status as CalendarStatus
from apps.gcalendar.models import Submission as CalendarSubmission
from apps.github.models import Status as SubmissionStatus
from apps.github.models import Submission
from apps.knowledge.models import Document
from apps.knowledge.models import Status as FileStatus
from apps.mcp.models import Call as McpCall
from apps.mcp.models import Status as McpStatus
from apps.meetings.models import ACTIVE as MEETING_ACTIVE
from apps.meetings.models import Status as MeetingStatus
from apps.meetings.models import visible as meetings
from apps.notion.models import Status as PageStatus
from apps.notion.models import Submission as PageSubmission
from apps.policy.models import ActionRequest
from apps.policy.models import Status as ActionStatus
from apps.research.models import ACTIVE as RESEARCH_ACTIVE
from apps.research.models import RESUMABLE, Research
from apps.research.models import Status as ResearchStatus
from apps.skills.models import SkillVersion
from apps.skills.models import Status as SkillStatus
from apps.telegram.models import Delivery
from apps.telegram.models import Status as DeliveryStatus

LIMIT = 60  # por tipo de trabalho

ACTIVE, WAITING, STOPPING, PAUSED = "ativa", "aguardando", "parando", "pausada"
DONE, FAILED, CANCELLED = "concluida", "falhou", "cancelada"


@dataclass
class Work:
    kind: str
    id: object
    title: str
    context: object
    agent: str
    state: str
    status: str  # a situação nas palavras da tela de origem
    started_at: datetime
    finished_at: datetime | None = None
    step: str = ""
    result: str = ""  # por que parou, o que falhou ou o que já foi feito
    project: object = None
    can: list[str] = field(default_factory=list)
    href: str = ""
    steps: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class Reader:
    label: str
    agent: str
    rows: Callable  # consulta já com o que a leitura precisa
    read: Callable[[object], Work]
    since: str  # campo de data usado no filtro de período


RESEARCH_STATES = {
    ResearchStatus.REVIEW: WAITING,
    ResearchStatus.PAUSING: STOPPING,
    ResearchStatus.CANCELLING: STOPPING,
    ResearchStatus.PAUSED: PAUSED,
    ResearchStatus.CANCELLED: CANCELLED,
    ResearchStatus.DONE: DONE,
    ResearchStatus.PARTIAL: DONE,
    ResearchStatus.FAILED: FAILED,
}


def _research(row: Research) -> Work:
    can = []
    if row.status in (ResearchStatus.QUEUED, ResearchStatus.RUNNING):
        can.append("pausar")
    if row.status in RESUMABLE:
        can.append("tentar" if row.status == ResearchStatus.FAILED else "retomar")
    ended = (ResearchStatus.CANCELLING, ResearchStatus.PARTIAL)
    if row.status in {*RESEARCH_ACTIVE, *RESUMABLE, ResearchStatus.REVIEW}.difference(ended):
        can.append("cancelar")
    done = sum(item["status"] == "feita" for item in row.searches)
    return Work(
        "pesquisa",
        row.pk,
        row.question,
        row.context,
        "pesquisa",
        RESEARCH_STATES.get(row.status, ACTIVE),
        row.get_status_display(),
        row.created_at,
        row.finished_at,
        step=f"{done} de {len(row.searches)} buscas feitas" if row.searches else "",
        result=row.reason,
        project=row.plan,
        can=can,
        href=f"/pesquisas/{row.pk}",
        steps=[
            {"text": item["text"] or "Abrir as páginas indicadas", "status": item["status"]}
            for item in row.searches
        ],
    )


def _meeting(row) -> Work:
    state = DONE
    if row.status in MEETING_ACTIVE:
        state = STOPPING if row.status == MeetingStatus.CANCELLING else ACTIVE
    elif row.read_lines < row.total_lines:
        state = PAUSED if row.reason.startswith("Interrompida") else FAILED
    return Work(
        "reuniao",
        row.pk,
        f"Ata: {row.title}",
        row.context,
        "reuniao",
        state,
        row.get_status_display(),
        row.started_at,
        row.finished_at,
        step=f"{row.read_lines} de {row.total_lines} falas lidas",
        result=row.reason,
        can=["cancelar"] if row.status == MeetingStatus.READING else [],
        href=f"/reunioes/{row.pk}",
    )


FIX_STATES = {
    FixStatus.CANCELLING: STOPPING,
    FixStatus.PLAN: WAITING,
    FixStatus.REVIEW: DONE,
    FixStatus.STOPPED: FAILED,
}


def _fix(row) -> Work:
    state = FIX_STATES.get(row.status, ACTIVE)
    if state == FAILED and row.reason.startswith("Interrompida"):
        state = CANCELLED
    return Work(
        "correcao",
        row.pk,
        f"Correção: {row.title}",
        row.context,
        "desenvolvedor",
        state,
        row.get_status_display(),
        row.started_at,
        row.finished_at,
        step=f"Rodada {row.rounds + 1}" if row.status == FixStatus.EDITING else "",
        result=row.reason,
        can=["cancelar"] if row.status in FIX_ACTIVE and state == ACTIVE else [],
        href=f"/codigo/{row.pk}",
    )


CHAT_STATES = {
    ChatStatus.DONE: DONE,
    ChatStatus.STOPPED: CANCELLED,
    ChatStatus.FAILED: FAILED,
}


def _reply(row: Message) -> Work:
    row = fail_if_lost(row)
    state, status, can = CHAT_STATES.get(row.status, ACTIVE), row.get_status_display(), []
    if row.status in CHAT_ACTIVE:
        if stream.stop_requested(row.pk):
            state, status = STOPPING, "Interrupção solicitada"
        else:
            can = ["cancelar"]
    calls = list(row.tool_calls.all())
    proposals = sum(call.action_id is not None for call in calls)
    result = row.error
    if state == CANCELLED and proposals:
        result = f"Antes disso, {proposals} proposta(s) já tinham sido preparadas."
    return Work(
        "chat",
        row.pk,
        row.conversation.title,
        row.context,
        "assistente",
        state,
        status,
        row.created_at,
        row.finished_at,
        step=f"{len(calls)} ferramenta(s) usada(s)" if calls else "",
        result=result,
        can=can,
        href=f"/chat?conversa={row.conversation_id}&contexto={row.context.slug}",
        steps=[{"text": call.label, "status": "feita" if call.ok else "falhou"} for call in calls],
    )


RUN_STATES = {
    RunStatus.DONE: DONE,
    RunStatus.SKIPPED: DONE,
    RunStatus.RETRY: WAITING,
    RunStatus.FAILED: FAILED,
    RunStatus.MISSED: FAILED,
    RunStatus.CANCELLED: CANCELLED,
}


def _run(row: Run) -> Work:
    return Work(
        "automacao",
        row.pk,
        row.automation.name,
        row.context,
        "automacoes",
        RUN_STATES[row.status],
        row.get_status_display(),
        row.due_at,
        None if row.status == RunStatus.RETRY else row.finished_at,
        step=f"Tentativa {row.attempts}" if row.attempts > 1 else "",
        result=" ".join(row.lines)[:500],
        can=["cancelar"] if row.status == RunStatus.RETRY else [],
        href="/automacoes",
    )


ACTION_STATES = {
    ActionStatus.PENDING: WAITING,
    ActionStatus.APPROVED: ACTIVE,
    ActionStatus.DONE: DONE,
    ActionStatus.REJECTED: CANCELLED,
    ActionStatus.EXPIRED: CANCELLED,
    ActionStatus.CANCELLED: CANCELLED,
    ActionStatus.FAILED: FAILED,
}


def _action(row: ActionRequest) -> Work:
    return Work(
        "acao",
        row.pk,
        row.summary,
        row.context,
        "portao",
        ACTION_STATES[row.status],
        row.get_status_display(),
        row.created_at,
        row.finished_at,
        result=row.result,
        can=["cancelar"] if row.status == ActionStatus.PENDING else [],
        href="/aprovacoes",
    )


def _skill(row: SkillVersion) -> Work:
    states = {SkillStatus.TESTING: ACTIVE, SkillStatus.APPROVED: DONE}
    return Work(
        "teste-de-skill",
        row.pk,
        f"{row.skill.slug}, versão {row.number}",
        row.context,
        "skills",
        states.get(row.status, FAILED),
        row.get_status_display(),
        row.queued_at,
        can=["tentar"] if row.status == SkillStatus.REJECTED else [],
        href=f"/skills/{row.skill_id}",
        steps=[
            {"text": line["name"], "status": "feita" if line["ok"] else "falhou"}
            for line in row.report
        ],
    )


def _file(row: Document) -> Work:
    states = {FileStatus.READY: DONE, FileStatus.FAILED: FAILED}
    state = states.get(row.status, ACTIVE)
    return Work(
        "arquivo",
        row.pk,
        row.name,
        row.context,
        "arquivos",
        state,
        row.get_status_display(),
        row.created_at,
        None if state == ACTIVE else row.changed_at,
        result=row.error,
        href=f"/arquivos?contexto={row.context.slug}",
    )


DELIVERY_STATES = {
    DeliveryStatus.SENT: DONE,
    DeliveryStatus.UNCERTAIN: FAILED,
    DeliveryStatus.FAILED: FAILED,
    DeliveryStatus.CANCELLED: CANCELLED,
}


def _delivery(row: Delivery) -> Work:
    return Work(
        "telegram",
        row.pk,
        f"{row.get_purpose_display()} pelo Telegram",
        row.context,
        "telegram",
        DELIVERY_STATES.get(row.status, ACTIVE),
        row.get_status_display(),
        row.created_at,
        row.finished_at,
        step=f"Tentativa {row.attempts}" if row.attempts > 1 else "",
        result=row.error,
        can=["cancelar"] if row.status == DeliveryStatus.QUEUED else [],
        href="/telegram",
    )


SUBMISSION_STATES = {
    SubmissionStatus.SENT: DONE,
    SubmissionStatus.UNCERTAIN: FAILED,
    SubmissionStatus.FAILED: FAILED,
    SubmissionStatus.CANCELLED: CANCELLED,
}


CALENDAR_STATES = {
    CalendarStatus.SENT: DONE,
    CalendarStatus.UNCERTAIN: FAILED,
    CalendarStatus.FAILED: FAILED,
    CalendarStatus.CANCELLED: CANCELLED,
}


def _calendar_submission(row: CalendarSubmission) -> Work:
    return Work(
        "google-agenda",
        row.pk,
        f"Compromisso em {row.calendar_name}: {row.title}",
        row.context,
        "google-agenda",
        CALENDAR_STATES.get(row.status, ACTIVE),
        row.get_status_display(),
        row.created_at,
        row.finished_at,
        step=f"Tentativa {row.attempts}" if row.attempts > 1 else "",
        result=row.error,
        can=["cancelar"] if row.status == CalendarStatus.QUEUED and not row.doubtful else [],
        href="/agenda/calendarios",
    )


PAGE_STATES = {
    PageStatus.SENT: DONE,
    PageStatus.UNCERTAIN: FAILED,
    PageStatus.FAILED: FAILED,
    PageStatus.CANCELLED: CANCELLED,
}


def _page_submission(row: PageSubmission) -> Work:
    return Work(
        "notion",
        row.pk,
        f"Página em {row.source_name}: {row.title}",
        row.context,
        "notion",
        PAGE_STATES.get(row.status, ACTIVE),
        row.get_status_display(),
        row.created_at,
        row.finished_at,
        step=f"Tentativa {row.attempts}" if row.attempts > 1 else "",
        result=row.error,
        can=["cancelar"] if row.status == PageStatus.QUEUED else [],
        href="/notion",
    )


MCP_STATES = {
    McpStatus.DONE: DONE,
    McpStatus.REFUSED: FAILED,
    McpStatus.UNCERTAIN: FAILED,
    McpStatus.FAILED: FAILED,
    McpStatus.CANCELLED: CANCELLED,
}


def _mcp_call(row: McpCall) -> Work:
    return Work(
        "mcp",
        row.pk,
        f"{row.tool} em {row.server_name}",
        row.context,
        "mcp",
        MCP_STATES.get(row.status, ACTIVE),
        row.get_status_display(),
        row.created_at,
        row.finished_at,
        step=f"Tentativa {row.attempts}" if row.attempts > 1 else "",
        result=row.error,
        can=["cancelar"] if row.status == McpStatus.QUEUED else [],
        href="/mcp",
    )


def _submission(row: Submission) -> Work:
    return Work(
        "github",
        row.pk,
        f"{row.get_purpose_display()} em {row.repository_name}: {row.title}",
        row.context,
        "github",
        SUBMISSION_STATES.get(row.status, ACTIVE),
        row.get_status_display(),
        row.created_at,
        row.finished_at,
        step=f"Tentativa {row.attempts}" if row.attempts > 1 else "",
        result=row.error,
        can=["cancelar"] if row.status == SubmissionStatus.QUEUED else [],
        href="/github",
    )


READERS = {
    "pesquisa": Reader(
        "Pesquisas",
        "pesquisa",
        lambda: Research.objects.select_related("context", "plan").defer("findings", "report"),
        _research,
        "created_at",
    ),
    "reuniao": Reader(
        "Atas de reunião",
        "reuniao",
        lambda: meetings().exclude(started_at=None),
        _meeting,
        "started_at",
    ),
    "correcao": Reader(
        "Correções de código",
        "desenvolvedor",
        fixes,
        _fix,
        "started_at",
    ),
    "chat": Reader(
        "Respostas do chat",
        "assistente",
        lambda: (
            Message.objects.filter(role=Role.ASSISTANT)
            .select_related("context", "conversation")
            .prefetch_related("tool_calls")
            .defer("content")
        ),
        _reply,
        "created_at",
    ),
    "automacao": Reader(
        "Automações",
        "automacoes",
        lambda: Run.objects.select_related("context", "automation"),
        _run,
        "finished_at",
    ),
    "acao": Reader(
        "Ações",
        "portao",
        lambda: ActionRequest.objects.select_related("context"),
        _action,
        "created_at",
    ),
    "teste-de-skill": Reader(
        "Testes de Skills",
        "skills",
        lambda: SkillVersion.objects.exclude(script="").select_related("context", "skill"),
        _skill,
        "queued_at",
    ),
    "arquivo": Reader(
        "Leitura de arquivos",
        "arquivos",
        lambda: Document.objects.select_related("context").filter(origin=""),
        _file,
        "created_at",
    ),
    "telegram": Reader(
        "Envios ao Telegram",
        "telegram",
        lambda: Delivery.objects.select_related("context"),
        _delivery,
        "created_at",
    ),
    "google-agenda": Reader(
        "Envios ao Google Agenda",
        "google-agenda",
        lambda: CalendarSubmission.objects.select_related("context"),
        _calendar_submission,
        "created_at",
    ),
    "notion": Reader(
        "Envios ao Notion",
        "notion",
        lambda: PageSubmission.objects.select_related("context"),
        _page_submission,
        "created_at",
    ),
    "mcp": Reader(
        "Usos de servidores MCP",
        "mcp",
        lambda: McpCall.objects.select_related("context"),
        _mcp_call,
        "created_at",
    ),
    "github": Reader(
        "Envios ao GitHub",
        "github",
        lambda: Submission.objects.select_related("context"),
        _submission,
        "created_at",
    ),
}
