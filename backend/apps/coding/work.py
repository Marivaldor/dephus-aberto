"""O trabalho da correção, sempre no worker, uma etapa por vez. Cada etapa é gravada antes da
seguinte, então uma queda repete no máximo a que estava em curso."""

import logging
import uuid
from datetime import timedelta

from django.core.cache import cache
from django.db import InterfaceError, OperationalError, transaction
from django.utils import timezone
from pydantic_ai.messages import ModelRequest, SystemPromptPart, UserPromptPart

from apps.ai import catalog, costs
from apps.ai.errors import AIError
from apps.ai.gateway import estimate_tokens, stream_reply
from apps.coding import checks, project, prompts
from apps.coding.models import ACTIVE, Fix, Status, Workspace
from apps.core.db import data_scope
from apps.github import code
from apps.github.client import Failure
from apps.github.services import Refused as GithubRefused
from apps.policy.gate import is_stopped, stop_signal
from apps.skills.runner import Unavailable

logger = logging.getLogger(__name__)

AGENT = "desenvolvedor"
LEASE = timedelta(seconds=150)  # sem sinal por mais tempo que isso, o processo caiu
MAX_ROUNDS = 3


class _Interrupted(Exception):
    """O dono pediu para parar, ou a parada geral foi ativada."""


def _key(kind: str, pk) -> str:
    return f"correcao:{kind}:{pk}"


def destination(context) -> dict:
    """Para quem o código vai, e se o contexto permite. O gateway confere de novo ao chamar."""
    model = catalog.models().get(costs.get_settings(context.owner_id).primary_model)
    if model is None:
        return {"name": "", "allowed": False}
    provider = catalog.providers()[model.provider]
    return {
        "name": f"{provider.name}, modelo {model.label}",
        "allowed": not provider.external or context.external_ai_allowed,
    }


def dispatch(fix: Fix) -> None:
    from apps.coding.tasks import advance_fix

    ids = str(fix.owner_id), str(fix.context_id), str(fix.pk)
    transaction.on_commit(lambda: advance_fix.delay(*ids))


def ask_to_stop(fix: Fix) -> None:
    fix.status = Status.CANCELLING
    fix.save(update_fields=["status"])
    transaction.on_commit(lambda: cache.set(_key("parar", fix.pk), "1", 3600))
    if not _alive(fix):
        dispatch(fix)


def _alive(fix: Fix) -> bool:
    return bool(fix.lease) and cache.get(_key("viva", fix.pk)) == str(fix.lease)


def _stop(fix: Fix, reason: str) -> None:
    """O que já está na cópia continua disponível para revisão."""
    changed = fix.rounds and Workspace.objects.filter(fix=fix).exclude(changes={}).exists()
    fix.status = Status.REVIEW if changed else Status.STOPPED
    fix.reason, fix.finished_at = reason[:300], timezone.now()


def _requested(fix: Fix) -> bool:
    if fix.status == Status.CANCELLING:
        _stop(fix, "Interrompida por você.")
    elif is_stopped(fix.owner_id):
        _stop(fix, "Interrompida pela parada geral.")
    else:
        return False
    return True


def _claim(ids, pk, token) -> tuple[Fix, Workspace | None] | None:
    with data_scope(*ids):
        fix = Fix.objects.select_for_update().filter(pk=pk, status__in=ACTIVE).first()
        if fix is None or _alive(fix):
            return None
        if _requested(fix):
            fix.lease = None
            fix.save()
            return None
        fix.lease, fix.worked_at = token, timezone.now()
        fix.save()
        cache.delete(_key("parar", pk))
        cache.set(_key("viva", pk), str(token), LEASE.total_seconds())
        return fix, Workspace.objects.filter(fix=fix).first()


class _Step:
    """Uma etapa, sem transação aberta. `result` guarda o que `_store` vai gravar."""

    def __init__(self, ids, fix: Fix, workspace: Workspace | None, token):
        self.ids, self.fix, self.workspace, self.token = ids, fix, workspace, token

    def going(self) -> bool:
        """Consulta só o cache: é chamada de dentro da leitura da resposta da IA."""
        cache.set(_key("viva", self.fix.pk), str(self.token), LEASE.total_seconds())
        return not (cache.get(_key("parar", self.fix.pk)) or stop_signal(self.ids[0]))

    def beat(self) -> None:
        if not self.going():
            raise _Interrupted

    def ask(self, system: str, prompt: str) -> str:
        reply = stream_reply(
            owner_id=self.ids[0],
            context_id=self.ids[1],
            agent=AGENT,
            task="analise" if self.fix.status == Status.ANALYZING else "correcao",
            messages=[ModelRequest(parts=[SystemPromptPart(system), UserPromptPart(prompt)])],
            prompt_size=estimate_tokens(system + prompt),
            on_text=lambda text: None,
            on_reset=lambda: None,
            keep_going=self.going,
            reference=self.fix.pk,
            job_limit=self.fix.budget_usd,
        )
        if reply.stopped:
            raise _Interrupted
        return reply.text

    def tests(self, files: dict) -> dict:
        self.beat()
        return checks.run(files)

    def run(self):
        """Faz a próxima etapa e devolve como gravá-la."""
        if self.workspace is None:
            found = code.copy(
                self.ids[0],
                self.fix.repository_id,
                self.fix.issue,
                project.Collector(),
                self.beat,
            )
            return lambda fix, _: _copied(fix, found)
        if self.fix.baseline is None:
            result = self.tests(self.workspace.files)
            return lambda fix, _: setattr(fix, "baseline", result)
        if self.fix.status == Status.ANALYZING:
            answer = self.ask(*prompts.analysis(self.fix, self.workspace))
            plan = prompts.read_analysis(answer, self.workspace.files)
            return lambda fix, _: _planned(fix, plan)
        return self.edit()

    def edit(self):
        files = self.workspace.files
        edits, explanation, risks = prompts.read_edition(
            self.ask(*prompts.edition(self.fix, self.workspace))
        )
        changes, refused = project.apply(files, self.workspace.changes, edits)
        before = self.tests(prompts.only_tests(files, changes))
        after = self.tests(
            {k: v for k, v in {**files, **changes}.items() if v is not None},
        )
        verdict = checks.verdict(before, after)
        left = prompts.feedback(refused, after, verdict)

        def store(fix: Fix, workspace: Workspace) -> None:
            workspace.changes, workspace.feedback = changes, left
            workspace.save(update_fields=["changes", "feedback"])
            fix.before, fix.after = before, after
            fix.explanation, fix.risks = explanation, risks
            fix.rounds += 1
            fix.version += 1
            if not left or fix.rounds >= MAX_ROUNDS:
                _stop(fix, "" if changes else "A IA não chegou a uma alteração válida.")

        return store


def _copied(fix: Fix, found: dict) -> None:
    Workspace.objects.create(
        owner_id=fix.owner_id,
        context_id=fix.context_id,
        fix=fix,
        files=found["files"],
        modes=found["modes"],
        skipped=found["skipped"],
    )
    fix.base = found["base"]
    if issue := found["problem"]:
        fix.title = issue["title"] or fix.title
        fix.problem = f"{issue['text']}\n\n{fix.problem}".strip()[:10_000]


def _planned(fix: Fix, plan: dict) -> None:
    fix.plan, fix.status, fix.finished_at = plan, Status.PLAN, timezone.now()


def advance(owner_id, context_id, pk) -> None:
    """Faz uma etapa e agenda a próxima."""
    ids, token = (owner_id, context_id), uuid.uuid4()
    claimed = _claim(ids, pk, token)
    if claimed is None:
        return
    store, reason = None, ""
    try:
        store = _Step(ids, *claimed, token).run()
    except _Interrupted:
        pass  # `_requested` confirma logo abaixo
    except (InterfaceError, OperationalError, Unavailable) as exc:
        # O banco ou o executor caiu. A correção segue ativa, e a varredura retoma a etapa.
        logger.warning("Serviço indisponível na correção %s: %s", pk, type(exc).__name__)
        return
    except prompts.BadAnswer:
        reason = "A IA não respondeu no formato esperado."
    except (AIError, Failure, GithubRefused, project.Refused) as exc:
        reason = getattr(exc, "message", "") or str(exc)
    except Exception:
        logger.exception("Falha inesperada na correção %s", pk)
        reason = "Erro interno. O detalhe está no registro do servidor."
    with data_scope(*ids):
        fix = Fix.objects.select_for_update().filter(pk=pk, lease=token).first()
        if fix is None:  # outro processo assumiu, ou o dono excluiu
            return
        if store:
            cancelling = fix.status == Status.CANCELLING
            store(fix, Workspace.objects.filter(fix=fix).first())
            if cancelling and fix.status in (Status.ANALYZING, Status.EDITING):
                fix.status = Status.CANCELLING
        elif reason:
            _stop(fix, reason)
        fix.lease = None
        if fix.status in ACTIVE and not _requested(fix):
            dispatch(fix)
        fix.save()


def sweep() -> None:
    """Reenvia correções cujo processo caiu ou cuja mensagem se perdeu na fila."""
    limit = timezone.now() - LEASE
    for fix in Fix.objects.filter(status__in=ACTIVE):
        if max(filter(None, [fix.worked_at, fix.started_at])) < limit and not _alive(fix):
            dispatch(fix)
