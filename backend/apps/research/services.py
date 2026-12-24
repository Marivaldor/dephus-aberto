"""Ciclo de uma pesquisa, em passos curtos. Cada passo grava o que fez antes do seguinte, então
uma queda do servidor repete no máximo a chamada que estava em curso."""

import logging
import uuid
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from pydantic_ai.messages import ModelRequest, SystemPromptPart, UserPromptPart

from apps.ai import costs
from apps.ai.catalog import SEARCH
from apps.ai.errors import AIError
from apps.ai.gateway import estimate_tokens, stream_reply
from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.db import data_scope
from apps.policy.gate import is_stopped, stop_signal
from apps.research import prompts, search
from apps.research.models import ACTIVE, RESUMABLE, Event, Research, Source, Status

logger = logging.getLogger(__name__)

AGENT = "pesquisa"
LEASE = timedelta(seconds=120)  # sem sinal por mais tempo que isso, o processo caiu
ATTEMPTS = 3
RETRY_SECONDS = 30
MAX_RUNNING = 5
BATCH = 5  # páginas lidas por chamada à IA
STOPPED = "A parada geral está ativa."


class Refused(Exception):
    """Pedido que não cabe na situação atual. O texto é mostrado ao dono."""


class _Interrupted(Exception):
    """O dono pediu pausa ou cancelamento, ou outro processo assumiu o trabalho."""


def log(action: str, research: Research, http=None, **details) -> None:
    """Pergunta, buscas e textos não vão para a auditoria."""
    record(
        action,
        request=http,
        user_id=research.owner_id,
        context_id=research.context_id,
        target=str(research.pk),
        details=details,
    )


def note(research: Research, text: str) -> None:
    Event.objects.create(
        owner_id=research.owner_id,
        context_id=research.context_id,
        research=research,
        text=text[:300],
    )


def dispatch(research: Research, wait: int = 0) -> None:
    from apps.research.tasks import advance_research

    ids = str(research.owner_id), str(research.context_id), str(research.pk)
    transaction.on_commit(lambda: advance_research.apply_async(ids, countdown=wait))


def _ensure_can_start(owner_id) -> None:
    if is_stopped(owner_id):
        raise Refused(STOPPED)
    if Research.objects.filter(owner_id=owner_id, status__in=ACTIVE).count() >= MAX_RUNNING:
        raise Refused(f"Já há {MAX_RUNNING} pesquisas em andamento. Espere uma terminar.")


# Decisões do dono. `research` vem sempre travada pela requisição.


def create(context, data: dict, http=None) -> Research:
    _ensure_can_start(context.owner_id)
    research = Research.objects.create(owner_id=context.owner_id, context=context, **data)
    note(research, "Pesquisa criada. A IA vai sugerir as buscas.")
    log("pesquisa.criada", research, http, orcamento_usd=str(research.budget_usd))
    dispatch(research)
    return research


def approve(research: Research, searches: list[str], http=None) -> None:
    """A partir daqui, e só com estes textos, algo sai para a internet."""
    if research.status != Status.REVIEW:
        raise Refused("As buscas desta pesquisa já foram decididas.")
    _ensure_can_start(research.owner_id)
    research.searches = [
        {"text": text, "status": "pendente", "found": 0, "attempts": 0} for text in searches
    ]
    if research.links:
        first = {"text": "", "status": "pendente", "found": 0, "attempts": 0}
        research.searches.insert(0, first)  # texto vazio: abrir as páginas indicadas
    if not research.searches:
        raise Refused("Escolha ao menos uma busca ou indique uma página.")
    note(research, f"Você aprovou {len(searches)} busca(s).")
    log("pesquisa.buscas_aprovadas", research, http, quantidade=len(searches))
    _start(research)


def _start(research: Research) -> None:
    now = timezone.now()
    research.status, research.reason = Status.QUEUED, ""
    research.started_at = research.started_at or now
    research.deadline_at = now + timedelta(minutes=research.minutes)
    research.finished_at = None
    research.save()
    dispatch(research)


def pause(research: Research, http=None) -> None:
    if research.status not in (Status.QUEUED, Status.RUNNING):
        raise Refused("Esta pesquisa não está em andamento.")
    _ask(research, Status.PAUSING, "Você pediu a pausa.")
    log("pesquisa.pausa_solicitada", research, http)


def cancel(research: Research, http=None) -> None:
    if research.status in (Status.DONE, Status.PARTIAL, Status.CANCELLED, Status.CANCELLING):
        raise Refused("Esta pesquisa já foi encerrada ou o cancelamento já foi pedido.")
    log("pesquisa.cancelamento_solicitado", research, http)
    if research.status in ACTIVE:
        _ask(research, Status.CANCELLING, "Você pediu o cancelamento.")
    else:  # ninguém está trabalhando: não há o que esperar
        _finish(research, Status.CANCELLED, "Cancelada por você.")


def _ask(research: Research, status: Status, text: str) -> None:
    research.status = status
    research.save()
    note(research, text)
    transaction.on_commit(lambda: cache.set(_key("parar", research.pk), "1", 3600))
    if not _alive(research):
        dispatch(research)


def resume(research: Research, budget: Decimal | None, minutes: int | None, http=None) -> None:
    """Continua de onde parou. O que já foi lido não é buscado nem cobrado de novo."""
    if research.status not in RESUMABLE:
        raise Refused("Esta pesquisa não pode ser retomada agora.")
    _ensure_can_start(research.owner_id)
    research.budget_usd = budget or research.budget_usd
    research.minutes = minutes or research.minutes
    for item in research.searches:
        if item["status"] == "falhou":
            item.update(status="pendente", attempts=0)
    note(research, "Você retomou a pesquisa.")
    log("pesquisa.retomada", research, http, orcamento_usd=str(research.budget_usd))
    if research.searches:
        _start(research)
    else:  # caiu antes de sugerir as buscas
        research.status, research.reason, research.finished_at = Status.PLANNING, "", None
        research.save()
        dispatch(research)


# Execução, sempre no worker.


def _key(kind: str, pk) -> str:
    return f"pesquisa:{kind}:{pk}"


def _alive(research: Research) -> bool:
    """O processo renova este sinal durante uma chamada longa. Ele vale para o passo atual."""
    return bool(research.lease) and cache.get(_key("viva", research.pk)) == str(research.lease)


def _finish(research: Research, status: Status, reason: str = "") -> None:
    if research.status == Status.CANCELLING:  # o pedido do dono vale mais que o fim natural
        status, reason = Status.CANCELLED, _effects(research)
    research.status, research.reason = status, reason[:300]
    research.lease, research.finished_at = None, timezone.now()
    if status in (Status.DONE, Status.PARTIAL):
        research.report = {**(research.report or {}), "gaps": _gaps(research)}
    research.save()
    note(research, " ".join(filter(None, [f"{Status(status).label}.", reason])))
    log(f"pesquisa.{status}", research)


def _gaps(research: Research) -> list[str]:
    gaps = []
    for item in research.searches:
        name = f"a busca “{item['text']}”" if item["text"] else "a leitura das páginas indicadas"
        if item["status"] == "pendente":
            gaps.append(f"Não foi feita {name}.")
        elif item["status"] == "falhou":
            gaps.append(f"Falhou {name}.")
        elif not item["found"]:
            gaps.append(f"Não trouxe resultado {name}.")
    unread = research.sources.filter(read=False).count()
    if unread:
        gaps.append(f"{unread} página(s) encontrada(s) não chegaram a ser lidas.")
    return gaps


def _requested(research: Research) -> bool:
    """Confirma pausa, cancelamento ou parada geral. Só aqui o pedido vira fato."""
    if research.status == Status.CANCELLING:
        _finish(research, Status.CANCELLED)
    elif research.status == Status.PAUSING:
        _finish(research, Status.PAUSED, "Pausada por você.")
    elif research.status in ACTIVE and is_stopped(research.owner_id):
        _finish(research, Status.PAUSED, "Pausada pela parada geral.")
    else:
        return False
    return True


def _effects(research: Research) -> str:
    done = sum(item["status"] != "pendente" for item in research.searches)
    spent = costs.total(research.pk)
    return f"Antes disso, {done} busca(s) já tinham sido feitas, com gasto de US$ {spent:.4f}."


class _Job:
    """O direito de um processo trabalhar em uma pesquisa, renovado enquanto ele dá sinal."""

    def __init__(self, owner_id, context_id, pk):
        self.ids, self.pk, self.token = (owner_id, context_id), pk, uuid.uuid4()

    def claim(self) -> Research | None:
        with data_scope(*self.ids):
            # Espera a trava: desistir aqui perderia o passo até a próxima varredura.
            found = Research.objects.select_for_update(of=["self"])
            research = found.filter(pk=self.pk, status__in=ACTIVE).first()
            if research is None or _alive(research) or _requested(research):
                return None
            if research.status == Status.QUEUED:
                research.status = Status.RUNNING
                note(research, "Pesquisa em andamento.")
            research.lease, research.worked_at = self.token, timezone.now()
            research.save()
            cache.delete(_key("parar", self.pk))
            self._beat()
            return research

    def _beat(self) -> None:
        cache.set(_key("viva", self.pk), str(self.token), LEASE.total_seconds())

    def keep_going(self) -> bool:
        """Consulta só o cache: é chamada de dentro da leitura da resposta da IA."""
        self._beat()
        return not (cache.get(_key("parar", self.pk)) or stop_signal(self.ids[0]))

    def write(self, change) -> None:
        """Grava o resultado de um passo e agenda o próximo, se o trabalho ainda for deste
        processo. Um pedido feito no meio é respeitado, mas o que já foi pago não se perde."""
        with data_scope(*self.ids):
            found = Research.objects.select_for_update().filter(pk=self.pk, lease=self.token)
            research = found.first()
            if research is None:
                return
            wait = change(research) or 0
            if research.lease is None:  # terminou
                return
            research.lease = None
            research.save()
            if not _requested(research) and research.status != Status.REVIEW:
                dispatch(research, wait)


def advance(owner_id, context_id, pk) -> None:
    """Dá um passo da pesquisa."""
    job = _Job(owner_id, context_id, pk)
    research = job.claim()
    if research is None:
        return
    try:
        change = _step(research, job)
    except _Interrupted:
        change = _nothing
    except prompts.BadAnswer:
        change = _stop_with("A IA não respondeu no formato esperado.")
    except AIError as exc:
        change = _over(exc.message) if exc.code == "budget_exceeded" else _stop_with(exc.message)
    except search.Failure as exc:
        change = _over(str(exc)) if exc.kind == "limite" else _stop_with(str(exc))
    except Exception:
        logger.exception("Falha inesperada na pesquisa %s", pk)
        change = _stop_with("Erro interno. O detalhe está no registro do servidor.")
    job.write(change)


def _nothing(research: Research) -> None:
    """O pedido do dono é confirmado logo depois, por `_requested`."""


def _stop_with(message: str):
    return lambda research: _finish(research, Status.FAILED, message)


def _over(message: str):
    """Orçamento ou prazo acabou: salva o que há, sem nenhuma chamada nova."""

    def change(research: Research) -> None:
        if research.searches:
            research.report = prompts.without_ai(research.findings)
            _finish(research, Status.PARTIAL, message)
        else:
            _finish(research, Status.FAILED, message)

    return change


def _step(research: Research, job: _Job):
    if research.status == Status.PLANNING:
        return _suggest(research, job)
    if research.deadline_at and research.deadline_at <= timezone.now():
        return _over(f"O prazo de {research.minutes} minuto(s) acabou.")
    with data_scope(*job.ids):
        unread = list(research.sources.filter(read=False)[:BATCH])
    if unread:
        return _read(research, job, unread)
    for position, item in enumerate(research.searches):
        if item["status"] == "pendente":
            return _search(research, job, position, item)
    return _write(research, job)


def _ask_ai(research: Research, job: _Job, task: str, texts: tuple[str, str]) -> str:
    system, prompt = texts
    reply = stream_reply(
        owner_id=job.ids[0],
        context_id=job.ids[1],
        agent=AGENT,
        task=task,
        messages=[ModelRequest(parts=[SystemPromptPart(system), UserPromptPart(prompt)])],
        prompt_size=estimate_tokens(system + prompt),
        on_text=lambda text: None,
        on_reset=lambda: None,
        keep_going=job.keep_going,
        reference=research.pk,
        job_limit=research.budget_usd,
    )
    if reply.stopped:
        raise _Interrupted
    return reply.text


def _suggest(research: Research, job: _Job):
    found = prompts.read_plan(_ask_ai(research, job, "plano", prompts.plan(research)))

    def change(research: Research) -> None:
        research.searches = [
            {"text": text, "status": "sugerida", "found": 0, "attempts": 0} for text in found
        ]
        if research.status == Status.PLANNING:
            research.status = Status.REVIEW
        note(research, f"A IA sugeriu {len(found)} busca(s). Confira antes que saiam.")

    return change


def _search(research: Research, job: _Job, position: int, item: dict):
    owner_id, context_id = job.ids
    client = search.client(owner_id)
    if client is None:
        raise search.Failure("chave", "Falta a chave da Tavily. Grave em IA e custos.")
    if client.external:
        with data_scope(owner_id, context_id):
            if not Context.objects.get(pk=context_id).external_ai_allowed:
                raise AIError("external_ai_blocked", "A IA externa está bloqueada neste contexto.")
    usage = costs.reserve(
        owner_id, context_id, AGENT, "busca", SEARCH, 1, 0, research.pk, research.budget_usd
    )
    try:
        if item["text"]:
            pages, credits = client.find(item["text"], research.domains)
        else:
            pages, credits = client.open(research.links)
    except search.Failure as exc:
        costs.settle(owner_id, usage, SEARCH, 0, 0, 0, reported=False)
        costs.mark_failure(owner_id, usage, exc.kind)
        if exc.kind in ("chave", "limite"):
            raise
        return _search_failed(position, exc)
    costs.settle(owner_id, usage, SEARCH, credits, 0, 0, reported=True)
    return _found(position, pages)


def _search_failed(position: int, exc: search.Failure):
    def change(research: Research) -> int:
        item = research.searches[position]
        item["attempts"] += 1
        if exc.kind == "ocupado" and item["attempts"] < ATTEMPTS:
            note(research, f"{exc} Nova tentativa em {RETRY_SECONDS} segundos.")
            return RETRY_SECONDS
        item["status"] = "falhou"
        note(research, f"Uma busca falhou. {exc}")
        return 0

    return change


def _found(position: int, pages: list[search.Page]):
    def change(research: Research) -> None:
        known = set(research.sources.values_list("url", flat=True))
        last = research.sources.aggregate(last=Max("number"))["last"] or 0
        fresh = [page for page in pages if page.url not in known and page.text.strip()]
        for number, page in enumerate(fresh, last + 1):
            Source.objects.create(
                owner_id=research.owner_id,
                context_id=research.context_id,
                research=research,
                number=number,
                search=position,
                url=page.url,
                title=page.title,
                published=page.published,
                text=page.text,
            )
        research.searches[position].update(status="feita", found=len(pages))
        note(research, f"Busca {position + 1}: {len(pages)} página(s), {len(fresh)} nova(s).")

    return change


def _read(research: Research, job: _Job, sources: list[Source]):
    answer = _ask_ai(research, job, "leitura", prompts.reading(research, sources))
    try:
        found, primary, refused = prompts.read_findings(answer, sources)
    except prompts.BadAnswer:
        found, primary, refused = [], set(), 0

    def change(research: Research) -> None:
        research.findings = [*research.findings, *found]
        for source in sources:
            Source.objects.filter(pk=source.pk).update(read=True, primary=source.number in primary)
        text = f"{len(sources)} página(s) lida(s), {len(found)} evidência(s) anotada(s)."
        if refused:
            text += f" {refused} recusada(s): o trecho citado não existe na página."
        note(research, text)

    return change


def _write(research: Research, job: _Job):
    if not research.findings:

        def nothing(research: Research) -> None:
            research.report = prompts.without_ai([])
            _finish(research, Status.PARTIAL, "Nenhuma evidência foi encontrada.")

        return nothing
    with data_scope(*job.ids):
        sources = list(research.sources.all())
    answer = _ask_ai(research, job, "sintese", prompts.writing(research, sources))
    report = prompts.read_report(answer, {f["source"] for f in research.findings})

    def change(research: Research) -> None:
        research.report = report
        _finish(research, Status.DONE)

    return change


def sweep() -> None:
    """Reenvia pesquisas cujo processo caiu ou cuja mensagem se perdeu na fila."""
    limit = timezone.now() - LEASE
    for research in Research.objects.filter(status__in=ACTIVE):
        last = max(filter(None, [research.worked_at, research.started_at, research.created_at]))
        if last < limit and not _alive(research):
            dispatch(research)
