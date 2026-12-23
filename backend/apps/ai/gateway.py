"""Único caminho do Dephus até um modelo de IA.

Ordem fixa: permissão do contexto, credencial, reserva de custo e só então a chamada.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic_ai.direct import model_request_stream
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.messages import (
    ModelMessage,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
)
from pydantic_ai.settings import ModelSettings

from apps.ai import catalog, chatgpt, costs
from apps.ai.errors import AIError
from apps.ai.models import ProviderCredential
from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.crypto import decrypt
from apps.core.db import data_scope

logger = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 8192
IDLE_TIMEOUT = 90
TOTAL_TIMEOUT = 600


@dataclass
class Reply:
    text: str = ""
    model: str = ""
    stopped: bool = False
    failures: list[dict] = field(default_factory=list)


@dataclass
class _Call:
    text: str = ""
    stopped: bool = False
    finish: str | None = None
    usage: object = None


def estimate_tokens(text: str) -> int:
    """Estimativa por excesso: em português, um token costuma ter mais de 3 bytes."""
    return len(text.encode()) // 3 + 8


def ensure_allowed(owner_id, context_id, model: catalog.Model) -> None:
    """Confere a regra do contexto direto no banco, a cada tentativa."""
    if not catalog.providers()[model.provider].external:
        return
    with data_scope(owner_id, context_id):
        context = Context.objects.filter(pk=context_id).first()
    if context is None or not context.external_ai_allowed:
        raise AIError("external_ai_blocked", "A IA externa está bloqueada neste contexto.")


def route(owner_id) -> list[catalog.Model]:
    with data_scope(owner_id):
        chosen = costs.get_settings(owner_id)
    available = catalog.models()
    models = [
        available[key]
        for key in dict.fromkeys([chosen.primary_model, chosen.fallback_model])
        if key in available
    ]
    if not models:
        raise AIError("no_model", "Escolha um modelo na tela de IA e custos.")
    return models


def _api_key(owner_id, provider: str) -> str:
    if not catalog.providers()[provider].external:
        return ""
    with data_scope(owner_id):
        credential = ProviderCredential.objects.filter(provider=provider).first()
    if credential is None:
        raise AIError("no_credential", "Falta a chave de acesso do provedor.")
    return decrypt(credential.api_key)


def stream_reply(
    *,
    owner_id,
    context_id,
    agent: str,
    task: str,
    messages: list[ModelMessage],
    prompt_size: int,
    on_text: Callable[[str], None],
    on_reset: Callable[[], None],
    keep_going: Callable[[], bool],
    reference=None,
    max_output: int = MAX_OUTPUT_TOKENS,
) -> Reply:
    """Gera a resposta. Se o modelo principal falhar, recomeça com o reserva."""
    # As bibliotecas dos provedores ocupam cerca de 70 MB: só o worker as carrega.
    from apps.ai import clients

    reply = Reply()
    last_error: AIError | None = None
    for model in route(owner_id):
        ensure_allowed(owner_id, context_id, model)
        plan, plan_model = model.provider == chatgpt.SLUG, ""
        try:
            if plan:
                if (agent, task) not in chatgpt.ALLOWED_TASKS:
                    raise AIError("plan_only_chat", "O plano do ChatGPT só atende ao chat.")
                access = chatgpt.access(owner_id)
                api_key, plan_model = access.token, access.model
            else:
                api_key = _api_key(owner_id, model.provider)
            usage_id = costs.reserve(
                owner_id, context_id, agent, task, model, prompt_size, max_output, reference
            )
        except AIError as exc:
            # Sem credencial ou sem teto para este modelo: o próximo ainda pode atender.
            last_error = exc
            reply.failures.append({"modelo": model.key, "motivo": exc.code})
            continue
        call = _Call()
        reason = ""
        try:
            asyncio.run(
                _run(
                    clients.build(model, api_key, plan_model),
                    messages,
                    call,
                    on_text,
                    keep_going,
                    None if plan else max_output,  # a rota do plano recusa esse limite
                )
            )
            if call.finish == "content_filter":
                reason = "recusada_pelo_provedor"
            elif not call.text and not call.stopped:
                reason = "resposta_vazia"
            elif plan and not call.finish and not call.stopped:
                reason = "resposta_incompleta"
        except (AgentRunError, TimeoutError, OSError) as exc:
            reason = _reason(exc)
            logger.warning("Falha no modelo %s: %s", model.key, reason)
        _settle(owner_id, usage_id, model, call, prompt_size, reason)
        if not reason:
            reply.text, reply.model, reply.stopped = call.text, model.key, call.stopped
            if reply.failures:
                _record_switch(owner_id, context_id, reply)
            return reply
        reply.failures.append({"modelo": model.key, "motivo": reason})
        last_error = AIError("provider_failed", _explain(reason))
        if call.text:
            on_reset()
    raise last_error


async def _run(client, messages, call: _Call, on_text, keep_going, max_output) -> None:
    settings = ModelSettings(timeout=IDLE_TIMEOUT)
    if max_output:
        settings["max_tokens"] = max_output
    async with (
        asyncio.timeout(TOTAL_TIMEOUT),
        model_request_stream(client, messages, model_settings=settings) as stream,
    ):
        events = aiter(stream)
        pending = asyncio.ensure_future(anext(events, None))
        try:
            while True:
                # Volta a cada meio segundo para atender o botão Parar mesmo sem texto novo.
                done, _ = await asyncio.wait({pending}, timeout=0.5)
                if not keep_going():
                    call.stopped = True
                    break
                if not done:
                    continue
                event = pending.result()
                if event is None:
                    break
                if text := _text_of(event):
                    call.text += text
                    on_text(text)
                pending = asyncio.ensure_future(anext(events, None))
        finally:
            if not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
            call.usage = stream.usage
        if not call.stopped:
            call.finish = stream.get().finish_reason


def _text_of(event) -> str:
    if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
        return event.part.content
    if isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
        return event.delta.content_delta
    return ""


def _settle(owner_id, usage_id, model, call: _Call, prompt_size: int, reason: str) -> None:
    usage = call.usage
    if usage and usage.output_tokens and not call.stopped:
        costs.settle(
            owner_id,
            usage_id,
            model,
            usage.input_tokens,
            usage.cache_read_tokens,
            usage.output_tokens,
            reported=True,
        )
    elif reason and not call.text:
        costs.settle(owner_id, usage_id, model, 0, 0, 0, reported=False)
    else:
        # Resposta interrompida: o provedor não informa o total. Estima por excesso.
        output = max(estimate_tokens(call.text), usage.output_tokens if usage else 0)
        costs.settle(owner_id, usage_id, model, prompt_size, 0, output, reported=False)
    if reason:
        costs.mark_failure(owner_id, usage_id, reason)


def _record_switch(owner_id, context_id, reply: Reply) -> None:
    with data_scope(owner_id):
        record(
            "ia.troca_de_modelo",
            user_id=owner_id,
            context_id=context_id,
            target=reply.model,
            details={"falhas": reply.failures},
        )


def _reason(exc) -> str:
    body = getattr(exc, "body", None)
    code = body.get("code") if isinstance(body, dict) else None
    code = code or getattr(exc, "provider_error_code", None) or ""
    if str(code).startswith("subscription_sharing_"):
        return str(code)[:80]
    status = getattr(exc, "status_code", None)
    return f"http_{status}" if status else type(exc).__name__


def _explain(reason: str) -> str:
    match reason:
        case "http_401" | "http_403":
            return "O provedor recusou a chave de acesso. Confira na tela de IA e custos."
        case "http_402":
            return "A conta no provedor está sem saldo."
        case "http_429":
            return "O provedor limitou as chamadas. Tente de novo em alguns minutos."
        case costs.PLAN_LIMIT:
            return "O limite do plano do ChatGPT foi atingido."
        case "subscription_sharing_user_not_eligible":
            return "A OpenAI não libera o uso do plano nesta conta."
        case "recusada_pelo_provedor":
            return "O provedor recusou responder a este pedido."
    return "O provedor de IA não respondeu. Tente de novo em alguns minutos."
