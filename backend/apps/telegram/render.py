"""Textos enviados ao Telegram. Saem como texto simples, sem marcação interpretada.

A mensagem nova nunca traz conteúdo: ele aparece ao tocar em Ver, por edição, que não gera
notificação. Assim nada particular fica na tela bloqueada."""

import re

from django.utils import timezone

from apps.briefing import services as briefing
from apps.briefing.models import Briefing, Section
from apps.policy import tools
from apps.policy.models import ActionRequest
from apps.policy.models import Status as ActionStatus
from apps.telegram.models import Connection, Delivery, Purpose
from apps.telegram.services import Rules, address

LIMIT = 3900  # o Telegram aceita 4096
HELP = (
    "Escreva uma pergunta para conversar com o Dephus.\n\n"
    "/resumo mostra o resumo de hoje\n"
    "/pendentes lista as ações que aguardam sua decisão\n"
    "/contexto escolhe o contexto da conversa\n"
    "/nova começa outra conversa\n"
    "/parar aciona a parada geral na hora"
)
THINKING = "Pensando..."
HIDDEN = "O texto deste contexto só aparece no painel."


def button(text: str, data: str) -> dict:
    return {"text": text, "callback_data": data}


def content(text: str, rows=()) -> dict:
    """Campos comuns ao envio e à edição. Sem botões, a edição remove os anteriores."""
    return {
        "text": text or "Sem texto.",
        "link_preview_options": {"is_disabled": True},
        "reply_markup": {"inline_keyboard": [list(row) for row in rows]},
    }


def cut(text: str, path: str, limit: int = LIMIT) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return f"{text[:limit].rstrip()}...\n\nO texto completo está no painel: {address(path)}"


def cover(items: list[Delivery], rules: Rules) -> dict:
    """A mensagem que chega ao celular."""
    first = items[0]
    if first.purpose == Purpose.REPLY:
        return content(THINKING)
    if first.purpose == Purpose.ACTION:
        text = "Uma ação aguarda sua decisão."
    elif any(item.notification.critical for item in items):
        text = "Aviso crítico do Dephus."
    else:
        text = "Novo aviso do Dephus." if len(items) == 1 else f"{len(items)} avisos do Dephus."
    if any(rules.allows(item.context_id, "content") for item in items):
        return content(text, [[button("Ver", f"v:{first.group.hex}")]])
    return content(f"{text}\nAbra o painel para ler: {address('/inicio')}")


def notices(items: list[Delivery], rules: Rules) -> dict:
    parts = []
    for item in items:
        notice = item.notification
        if not rules.allows(item.context_id, "content"):
            parts.append(HIDDEN)
            continue
        lines = [f"{item.context.name}: {notice.title}", notice.body]
        if notice.source == briefing.SOURCE:
            lines.append(summary(item.owner_id, rules))
        elif notice.link:
            lines.append(address(notice.link))
        parts.append("\n".join(filter(None, lines)))
    return content(cut("\n\n".join(parts), "/inicio"))


def summary(owner_id, rules: Rules) -> str:
    """O resumo de hoje, só com os contextos liberados para o Telegram."""
    allowed = [c.pk for c in rules.allowed("content")]
    today = Briefing.objects.filter(owner_id=owner_id, date=timezone.localdate()).first()
    if today is None:
        return "Ainda não há resumo de hoje."
    items = list(today.items.select_related("context"))
    parts = []
    for key, label in Section.choices:
        lines = [
            f"- {i.context.name}: {i.title}" + (f" ({i.detail})" if i.detail else "")
            for i in items
            if i.section == key and i.context_id in allowed
        ]
        if lines:
            parts.append("\n".join([label.upper(), *lines]))
    hidden = sum(item.context_id not in allowed for item in items)
    if hidden:
        parts.append(f"Itens de contextos não liberados para o Telegram: {hidden}. Veja no painel.")
    return "\n\n".join(parts) or "Nada pede sua atenção hoje."


def _impact(tool: tools.Tool) -> str:
    if tool.external:
        return "sai do Dephus e outras pessoas podem ver."
    return "não pode ser desfeita." if tool.destructive else "só no Dephus."


def action(item: Delivery, connection: Connection) -> tuple[dict, bool]:
    """O pedido completo. Só oferece Aprovar se tudo o que será feito coube na mensagem."""
    request: ActionRequest = item.action
    tool = tools.get(request.tool)
    until = timezone.localtime(request.expires_at)
    text = "\n".join(
        [
            f"{item.context.name}: {request.summary}",
            "",
            *[f"- {line}" for line in request.preview],
            "",
            f"O que faz: {tool.description}",
            f"Impacto: {_impact(tool)}",
            f"Vale até {until:%d/%m às %H:%M}.",
        ]
    )
    if request.status != ActionStatus.PENDING:
        return content(cut(outcome(request), "/aprovacoes")), False
    refuse = button("Recusar", f"r:{item.pk.hex}")
    if tool.always_asks or not connection.can_approve or len(text) > LIMIT:
        why = "A aprovação deste pedido é feita no painel"
        body = f"{cut(text, '/aprovacoes', 3500)}\n\n{why}: {address('/aprovacoes')}"
        return content(body, [[refuse]]), True
    return content(text, [[button("Aprovar", f"a:{item.pk.hex}"), refuse]]), True


def outcome(request: ActionRequest) -> str:
    result = f"\n{request.result}" if request.result else ""
    return f"{request.summary}\n\nSituação: {request.get_status_display()}.{result}"


def reply(item: Delivery, rules: Rules) -> dict:
    message = item.reply
    path = f"/chat?conversa={message.conversation_id}&contexto={item.context.slug}"
    if not rules.allows(item.context_id, "chat"):
        return content(f"A resposta está no painel: {address(path)}")
    text = _plain(message.content)
    if message.error:
        text = f"{text}\n\n{message.error}"
    return content(cut(text, path))


def _plain(text: str) -> str:
    """O modelo costuma marcar negrito e títulos, que aqui apareceriam como símbolos."""
    text = re.sub(r"^#{1,6} +", "", text, flags=re.MULTILINE)
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text)
