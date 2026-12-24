"""Ferramentas que o modelo pode pedir durante uma resposta.

O modelo só escolhe o nome e os argumentos. Aqui se confere, a cada chamada, a parada geral, a
chave do contexto, os argumentos e os limites. Consultas só leem o contexto da conversa. Propostas
passam pelo portão e sempre esperam o dono, porque um texto lido pode ter influenciado o modelo.
"""

import json
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from time import monotonic
from typing import Annotated

from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_ai.tools import ToolDefinition

from apps.agenda.models import between
from apps.agenda.services import CREATE as CREATE_EVENT
from apps.ai.gateway import Toolbox
from apps.audit.services import record
from apps.chat import stream
from apps.chat.models import FileUse, Message, ToolCall
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import data_scope
from apps.knowledge import services as knowledge
from apps.policy import gate
from apps.policy.models import ActionRequest
from apps.skills import data, manifest
from apps.skills import services as skills
from apps.todo.services import CREATE as CREATE_TASK

logger = logging.getLogger(__name__)

MAX_RESULT = 8_000
MAX_ARGUMENTS = 40_000
MAX_PROPOSALS = 5  # por resposta
MAX_FILE_USES = 30
SKILL_PREFIX = "skill_"
SOURCE = "chat"
OFF = "As ferramentas foram desligadas para esta conversa."


class Refused(Exception):
    """O motivo volta ao modelo e aparece para o dono."""


@dataclass
class Outcome:
    text: str  # o que o modelo recebe
    shown: str = ""  # o que fica guardado, quando difere
    action: ActionRequest | None = None


class _Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NoArguments(_Arguments):
    pass


class Period(_Arguments):
    inicio: date = Field(description="Primeiro dia, AAAA-MM-DD")
    fim: date = Field(description="Último dia, AAAA-MM-DD. Até 60 dias depois do início")


class FileQuery(_Arguments):
    busca: str = Field(min_length=3, max_length=500, description="Assunto procurado")


Title = Annotated[str, Field(min_length=1, max_length=200)]


class NewTask(_Arguments):
    titulo: Title
    notas: str = Field(default="", max_length=2000)
    prazo: date | None = Field(default=None, description="AAAA-MM-DD")


class NewEvent(_Arguments):
    titulo: Title
    inicio: datetime = Field(description="Horário de Brasília, AAAA-MM-DDTHH:MM")
    fim: datetime | None = Field(default=None, description="Sem fim, dura uma hora")
    local: str = Field(default="", max_length=300)


def _tasks(reply: Message, args) -> Outcome:
    found = data.tasks(reply.context)
    lines = [
        f"- {t['titulo']} | prazo: {t['prazo'] or 'sem prazo'}"
        + (f" | responsável: {t['responsavel']}" if t["responsavel"] else "")
        + (f" | notas: {t['notas'][:300]}" if t["notas"] else "")
        for t in found
    ]
    return Outcome("\n".join(lines) or "Nenhuma tarefa em aberto neste contexto.")


def _local(moment: datetime) -> datetime:
    """Sem fuso informado, vale o horário de Brasília."""
    return timezone.make_aware(moment) if timezone.is_naive(moment) else timezone.localtime(moment)


def _events(reply: Message, args: Period) -> Outcome:
    if args.fim < args.inicio:
        raise Refused("O fim vem antes do início.")
    start = _local(datetime.combine(args.inicio, datetime.min.time()))
    end = _local(datetime.combine(args.fim, datetime.min.time())) + timedelta(days=1)
    lines = [
        f"- {e['inicio']} a {e['fim']}: {e['titulo']}"
        + (f" | local: {e['local']}" if e["local"] else "")
        + ("" if e["confirmado"] else " | a confirmar")
        for e in data.events(reply.context, start, end)
    ]
    return Outcome("\n".join(lines) or "Nenhum compromisso neste contexto no período.")


def _files(reply: Message, args: FileQuery) -> Outcome:
    used = {use.chunk_id: use.number for use in reply.file_uses.all()}
    parts = []
    for chunk in knowledge.recall(reply.context, args.busca):
        if chunk.pk not in used:
            if len(used) >= MAX_FILE_USES:
                break
            used[chunk.pk] = max(used.values(), default=0) + 1
            FileUse.objects.create(
                owner_id=reply.owner_id,
                context_id=reply.context_id,
                message=reply,
                chunk=chunk,
                number=used[chunk.pk],
            )
        parts.append(knowledge.excerpt(chunk, used[chunk.pk]))
    if not parts:
        return Outcome("Nenhum trecho encontrado nos arquivos deste contexto.")
    # O texto fica só no arquivo: excluí-lo precisa bastar para que ele suma daqui também.
    shown = f"{len(parts)} trechos enviados." if len(parts) > 1 else "1 trecho enviado."
    return Outcome("Cite o número entre colchetes ao usar.\n" + "\n\n".join(parts), shown)


def _propose(reply: Message, tool: str, arguments, summary: str, preview: list) -> Outcome:
    if reply.tool_calls.exclude(action=None).count() >= MAX_PROPOSALS:
        raise Refused(f"Limite de {MAX_PROPOSALS} propostas por resposta atingido.")
    request = gate.propose(
        reply.context,
        tool,
        arguments,
        summary=summary[:300],
        preview=preview,
        source=SOURCE,
        always_ask=True,
    )
    if request is None:
        raise Refused("O nível de autonomia deste contexto não permite preparar ações.")
    return Outcome(
        f"Proposta preparada, ainda não executada: {summary}. Aguarda o dono.", "", request
    )


def _task(reply: Message, args: NewTask) -> Outcome:
    due = f"Prazo em {args.prazo:%d/%m/%Y}" if args.prazo else "Sem prazo"
    return _propose(
        reply,
        CREATE_TASK,
        {"titulo": args.titulo, "notas": args.notas, "prazo": args.prazo and str(args.prazo)},
        f"Criar a tarefa {args.titulo}",
        [args.titulo, *([args.notas] if args.notas else []), due],
    )


def _event(reply: Message, args: NewEvent) -> Outcome:
    start = _local(args.inicio)
    end = _local(args.fim) if args.fim else start + timedelta(hours=1)
    if end <= start:
        raise Refused("O fim precisa ser depois do início.")
    if start < timezone.now():
        raise Refused("O início já passou.")
    same_day = start.date() == end.date()
    preview = [
        args.titulo,
        f"{start:%d/%m/%Y %H:%M} até {end:{'%H:%M' if same_day else '%d/%m/%Y %H:%M'}}",
        *([args.local] if args.local else []),
    ]
    conflicts = between(start, end).filter(context=reply.context)[:3]
    preview += [f"No mesmo horário: {event.title}" for event in conflicts]
    return _propose(
        reply,
        CREATE_EVENT,
        {
            "titulo": args.titulo,
            "inicio": start.isoformat(),
            "fim": end.isoformat(),
            "local": args.local,
        },
        f"Criar o compromisso {args.titulo}",
        preview,
    )


@dataclass(frozen=True)
class ChatTool:
    label: str
    description: str
    arguments: type[_Arguments]
    run: Callable  # (resposta, argumentos) -> Outcome
    proposes: bool = False


TOOLS = {
    "consultar_tarefas": ChatTool(
        "Consultar tarefas",
        "Lista as tarefas em aberto deste contexto, com prazo e responsável.",
        NoArguments,
        _tasks,
    ),
    "consultar_agenda": ChatTool(
        "Consultar agenda",
        "Lista os compromissos deste contexto em um período.",
        Period,
        _events,
    ),
    "buscar_arquivos": ChatTool(
        "Buscar nos arquivos",
        "Busca trechos nos arquivos deste contexto, por palavras e por significado. Use quando os "
        "trechos já recebidos não bastarem.",
        FileQuery,
        _files,
    ),
    "propor_tarefa": ChatTool(
        "Propor tarefa",
        "Prepara uma tarefa para o dono aprovar. Só quando o dono pedir.",
        NewTask,
        _task,
        proposes=True,
    ),
    "propor_compromisso": ChatTool(
        "Propor compromisso",
        "Prepara um compromisso para o dono aprovar. Só quando o dono pedir.",
        NewEvent,
        _event,
        proposes=True,
    ),
}


def _offered(context: Context) -> list[ToolDefinition]:
    found = [
        ToolDefinition(
            name=name,
            description=tool.description,
            parameters_json_schema=tool.arguments.model_json_schema(),
        )
        for name, tool in TOOLS.items()
        if not tool.proposes or context.autonomy_level >= AutonomyLevel.COPILOT
    ]
    return found + [
        ToolDefinition(
            name=SKILL_PREFIX + slug.replace("-", "_"),
            description=header.description,
            parameters_json_schema=manifest.input_schema(header),
        )
        for slug, (_, header) in skills.enabled(context).items()
    ]


def toolbox(reply: Message) -> Toolbox | None:
    """Chame no escopo da conversa. Devolve None quando o chat deve responder só com texto."""
    if not reply.context.chat_tools or gate.is_stopped(reply.owner_id):
        return None
    definitions = _offered(reply.context)
    names = {definition.name for definition in definitions}
    mark = secrets.token_hex(6)  # quem escreveu os dados não conhece a marca

    def run(name: str, arguments: str) -> str:
        text = _call(reply.owner_id, reply.context_id, reply.pk, name, arguments, names)
        return f"<resultado-{mark}>\n{text}\n</resultado-{mark}>"

    return Toolbox(definitions, run)


def _call(owner_id, context_id, reply_id, name: str, arguments: str, names: set[str]) -> str:
    started = monotonic()
    ok, label = True, name[:60]
    try:
        if name not in names:
            raise Refused("Esta ferramenta não existe.")
        if len(arguments) > MAX_ARGUMENTS:
            raise Refused("Os argumentos são grandes demais.")
        with data_scope(owner_id, context_id):
            reply = Message.objects.select_related("context").get(pk=reply_id)
            if not reply.context.chat_tools or gate.is_stopped(owner_id):
                raise Refused(OFF)
        if name in TOOLS:
            label = TOOLS[name].label
            args = TOOLS[name].arguments.model_validate_json(arguments or "{}")
            with data_scope(owner_id, context_id):
                outcome = TOOLS[name].run(reply, args)
                return _keep(reply, name, label, arguments, True, outcome, started)
        slug = name.removeprefix(SKILL_PREFIX).replace("_", "-")
        label = f"Skill {slug}"
        # Fora da transação: o script pode levar vários segundos.
        outcome = Outcome(skills.use(owner_id, reply.context, slug, json.loads(arguments or "{}")))
    except ValidationError as exc:
        ok, outcome = False, Outcome(f"Argumentos recusados: {manifest.explain(exc)}")
    except (Refused, skills.Invalid) as exc:
        ok, outcome = False, Outcome(str(exc))
    except ValueError:
        ok, outcome = False, Outcome("Os argumentos não estão em JSON válido.")
    except Exception:
        logger.exception("Falha na ferramenta %s", name[:60])
        ok, outcome = False, Outcome("Erro interno ao usar a ferramenta.")
    with data_scope(owner_id, context_id):
        reply = Message.objects.filter(pk=reply_id).first()
        if reply is None:  # a conversa foi excluída durante a resposta
            return OFF
        return _keep(reply, name, label, arguments, ok, outcome, started)


def _keep(reply, name, label, arguments, ok, outcome: Outcome, started) -> str:
    """Guarda o que foi pedido e devolvido, na mesma transação da proposta."""
    text = outcome.text.replace("\0", "")
    if len(text) > MAX_RESULT:
        text = text[:MAX_RESULT] + "\n(resultado cortado: era maior que o limite)"
    call = ToolCall.objects.create(
        owner_id=reply.owner_id,
        context_id=reply.context_id,
        message=reply,
        position=reply.tool_calls.count() + 1,
        tool=name[:60].replace("\0", ""),
        label=label[:120].replace("\0", ""),
        arguments=arguments[:2000].replace("\0", ""),
        ok=ok,
        result=outcome.shown or text,
        duration_ms=round((monotonic() - started) * 1000),
        action=outcome.action,
    )
    record(
        "chat.ferramenta",
        user_id=reply.owner_id,
        context_id=reply.context_id,
        target=str(call.pk),
        details={"ferramenta": call.tool if ok or name in TOOLS else "recusada", "ok": ok},
    )
    stream.publish(reply.pk, "tool", label)
    return text
