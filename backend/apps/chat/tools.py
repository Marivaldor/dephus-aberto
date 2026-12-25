"""Ferramentas que o modelo pode pedir durante uma resposta.

O modelo só escolhe o nome e os argumentos. Aqui se confere, a cada chamada, a parada geral, a
chave do contexto, os argumentos e os limites. Consultas só leem o contexto da conversa. Propostas
passam pelo portão e sempre esperam o dono, porque um texto lido pode ter influenciado o modelo.
"""

import json
import logging
import secrets
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from time import monotonic
from typing import Annotated

from django.utils import timezone
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_ai.tools import ToolDefinition

from apps.agenda.models import between, calendars
from apps.agenda.services import CREATE as CREATE_EVENT
from apps.agenda.services import RESCHEDULE
from apps.ai.gateway import Toolbox
from apps.audit.services import record
from apps.chat import reschedule, stream
from apps.chat.models import FileUse, Message, Role, ToolCall
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import data_scope
from apps.gcalendar import services as gcalendar
from apps.github import code
from apps.github import services as github
from apps.github.client import Failure
from apps.knowledge import services as knowledge
from apps.mcp import services as mcp
from apps.mcp.models import Mode, ServerTool
from apps.notion import content as notion_text
from apps.notion import services as notion
from apps.policy import gate
from apps.policy.models import ActionRequest
from apps.skills import data, manifest
from apps.skills import services as skills
from apps.todo.services import CREATE as CREATE_TASK

logger = logging.getLogger(__name__)

MAX_RESULT = 8_000
MAX_CODE = 24_000  # código de um projeto, por consulta
MAX_README = 4_000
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
    options: list = field(default_factory=list)  # ações prontas, à espera da escolha do dono
    limit: int = MAX_RESULT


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


class NewGoogleEvent(NewEvent):
    calendario: str = Field(default="", max_length=300, description="Vazio se houver só um")


class NewTime(_Arguments):
    compromisso: str = Field(max_length=200, description="Palavras do título, como o dono disse")
    dias: list[date] = Field(min_length=1, max_length=3, description="AAAA-MM-DD")
    hora: time | None = Field(
        default=None, description="HH:MM, só se o dono disse. Sem horário dito, deixe vazio"
    )


class ProjectQuery(_Arguments):
    repositorio: str = Field(default="", max_length=200, description="Vazio consulta todos")
    busca: str = Field(default="", max_length=100, description="Palavra do título ou etiqueta")


class CodeTree(_Arguments):
    repositorio: str = Field(max_length=200, description="No formato dono/nome")
    pasta: str = Field(default="", max_length=300, description="Vazio mostra o projeto inteiro")


class CodeFiles(_Arguments):
    repositorio: str = Field(max_length=200, description="No formato dono/nome")
    arquivos: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(
        min_length=1, max_length=6, description="Caminhos como aparecem em ver_projeto_github"
    )
    linha_inicial: int = Field(
        default=1, ge=1, description="Para continuar um arquivo cortado. Peça só ele"
    )


class NewIssue(_Arguments):
    repositorio: str = Field(max_length=200, description="No formato dono/nome")
    titulo: Title
    texto: str = Field(default="", max_length=github.MAX_BODY, description="Em Markdown")


class NewPage(_Arguments):
    titulo: Title
    texto: str = Field(default="", max_length=notion.MAX_BODY, description="Em Markdown")
    destino: str = Field(default="", max_length=200, description="Vazio se houver só um")


class NewComment(_Arguments):
    repositorio: str = Field(max_length=200, description="No formato dono/nome")
    numero: int = Field(ge=1, le=10**9, description="Número da issue ou do pull request")
    texto: str = Field(min_length=1, max_length=github.MAX_BODY, description="Em Markdown")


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
        (
            f"- {e['inicio'][:10]}, dia inteiro"
            if e["dia_inteiro"]
            else f"- {e['inicio']} a {e['fim']}"
        )
        + f": {e['titulo']}"
        + (f" | local: {e['local']}" if e["local"] else "")
        + ("" if e["confirmado"] else " | a confirmar")
        for e in data.events(reply.context, start, end)
    ]
    lines = lines or ["Nenhum compromisso neste contexto no período."]
    if any(c.error or c.is_stale for c in calendars().filter(context=reply.context)):
        lines.append("Atenção: há um calendário externo sem leitura recente.")
    return Outcome("\n".join(lines))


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


def _schedule(reply: Message, args: NewEvent) -> tuple[dict, list[str]]:
    """Os argumentos comuns e o que o pedido mostra, com o que já ocupa o horário."""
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
    taken = between(start, end).filter(context=reply.context, busy=True)[:3]
    preview += [f"No mesmo horário: {event.title}" for event in taken]
    return {
        "titulo": args.titulo,
        "inicio": start.isoformat(),
        "fim": end.isoformat(),
        "local": args.local,
    }, preview


def _event(reply: Message, args: NewEvent) -> Outcome:
    arguments, preview = _schedule(reply, args)
    return _propose(reply, CREATE_EVENT, arguments, f"Criar o compromisso {args.titulo}", preview)


def _move(event, start: datetime) -> dict:
    """Uma ação pronta, com tudo o que o dono precisa ver antes de escolher."""
    was, start = timezone.localtime(event.starts_at), timezone.localtime(start)
    end = start + (event.ends_at - event.starts_at)
    preview = [event.title, f"De {was:%d/%m/%Y %H:%M} para {start:%d/%m/%Y %H:%M} até {end:%H:%M}"]
    if not reschedule.is_free(event, start, end):
        preview.append("Atenção: já há compromisso neste horário.")
    return {
        "arguments": {
            "compromisso": str(event.pk),
            "era": event.starts_at.isoformat(),
            "era_ate": event.ends_at.isoformat(),
            "inicio": start.isoformat(),
            "fim": end.isoformat(),
        },
        "summary": f"Remarcar {event.title}"[:300],
        "preview": preview,
    }


def _reschedule(reply: Message, args: NewTime) -> Outcome:
    events, only_external = reschedule.matching(reply.context, args.compromisso)
    if only_external:
        raise Refused("Este compromisso veio do Google Agenda e só pode ser mudado lá.")
    if not events:
        raise Refused("Nenhum compromisso futuro deste contexto tem estas palavras no título.")
    asked = Message.objects.filter(
        conversation_id=reply.conversation_id, role=Role.USER, created_at__lte=reply.created_at
    ).latest("created_at")
    moves = reschedule.moves(events, sorted(set(args.dias)), args.hora, asked.content)
    if not moves:
        raise Refused("Não há horário livre nesses dias. Pergunte outro dia ao dono.")
    options = [_move(*move) for move in moves]
    if len(options) == 1:
        only = options[0]
        return _propose(reply, RESCHEDULE, only["arguments"], only["summary"], only["preview"])
    if reply.context.autonomy_level < AutonomyLevel.COPILOT:
        raise Refused("O nível de autonomia deste contexto não permite preparar ações.")
    if reply.tool_calls.exclude(options=[]).exists():
        raise Refused("Já há opções à espera do dono nesta resposta.")
    lines = "\n".join(f"- {o['preview'][0]}: {o['preview'][1]}" for o in options)
    return Outcome(
        "O pedido tem mais de um sentido. Nada foi alterado. O dono vê estas opções na tela e "
        f"escolhe uma. Não escolha por ele.\n{lines}",
        options=options,
    )


def choose(call: ToolCall, position: int, http=None) -> ActionRequest:
    """`call` deve vir travada. Tocar na opção, com o compromisso e o horário à vista, é a
    confirmação do dono: o pedido nasce e é aprovado no mesmo passo."""
    if call.action_id:
        raise gate.Refused("Uma opção já foi escolhida.")
    if not 0 <= position < len(call.options):
        raise gate.Refused("Esta opção não existe.")
    if call.created_at < timezone.now() - gate.VALID_FOR:
        raise gate.Refused("Estas opções venceram. Peça de novo.")
    option = call.options[position]
    if datetime.fromisoformat(option["arguments"]["inicio"]) <= timezone.now():
        raise gate.Refused("Este horário já passou.")
    request = gate.propose(
        call.context,
        RESCHEDULE,
        option["arguments"],
        summary=option["summary"],
        preview=option["preview"],
        source=SOURCE,
        always_ask=True,
    )
    if request is None:
        raise gate.Refused("A parada geral ou o nível de autonomia não permite esta ação.")
    call.action = request
    call.save(update_fields=["action"])
    return gate.approve(request, request.fingerprint, http)


def _google_event(reply: Message, args: NewGoogleEvent) -> Outcome:
    options = list(gcalendar.writable(reply.context))
    wanted = args.calendario.casefold()
    found = [c for c in options if wanted in ("", c.name.casefold(), c.external_id.casefold())]
    if len(found) != 1:
        names = ", ".join(map(str, options)) or "nenhum"
        raise Refused(f"Informe o calendário. Com escrita permitida neste contexto: {names}.")
    arguments, preview = _schedule(reply, args)
    if datetime.fromisoformat(arguments["fim"]) <= timezone.now():
        raise Refused("Este horário já passou.")
    return _propose(
        reply,
        gcalendar.CREATE,
        {"calendario": found[0].external_id, **arguments},
        f"Criar o compromisso {args.titulo} no calendário {found[0]}",
        [f"Google Agenda: {found[0]}, sem convidados", *preview],
    )


def _notion_page(reply: Message, args: NewPage) -> Outcome:
    options = notion.writable(reply.context)
    wanted = args.destino.casefold()
    found = [s for s in options if wanted in ("", s.name.casefold())]
    if len(found) != 1:
        names = ", ".join(map(str, options)) or "nenhum"
        raise Refused(f"Informe o destino. Com escrita permitida neste contexto: {names}.")
    text = notion_text.harmless(args.texto)  # o pedido mostra exatamente o que será enviado
    return _propose(
        reply,
        notion.CREATE,
        {"destino": str(found[0].pk), "titulo": args.titulo, "texto": text},
        f"Criar a página {args.titulo} em {found[0]}",
        [f"Notion: dentro de {found[0]}", args.titulo, *([text] if text else [])],
    )


def _describe(item) -> str:
    marks = [
        item.get_kind_display(),
        f"de {item.author}",
        f"atualizado em {timezone.localtime(item.updated_at):%d/%m/%Y}",
        *(["etiquetas: " + ", ".join(item.labels)] if item.labels else []),
        *(["atribuído ao dono"] if item.assigned else []),
        *(["espera a revisão do dono"] if item.review else []),
    ]
    return f"- {item} | " + " | ".join(marks)


def _projects(reply: Message, args: ProjectQuery) -> Outcome:
    rows = github.repositories().filter(context=reply.context)
    if args.repositorio:
        rows = rows.filter(name__iexact=args.repositorio)
    if not (rows := list(rows)):
        raise Refused("Este repositório não está neste contexto.")
    lines, wanted, count = [], args.busca.casefold(), 0
    for repository in rows:
        read = repository.synced_at
        when = f"lido em {timezone.localtime(read):%d/%m/%Y %H:%M}" if read else "ainda não lido"
        lines.append(f"Repositório {repository.name}, {when}")
        lines += [f"- Atenção: {gap}" for gap in filter(None, [repository.error, *repository.gaps])]
        for check in repository.checks.filter(item=None):
            lines.append(f"- Testes: {check.workflow}, {check.get_result_display()}")
        for item in sorted(repository.items.all(), key=github.priority):
            if wanted in f"{item.title} {' '.join(item.labels)}".casefold():
                count += 1
                lines.append(_describe(item))
    # Os títulos ficam só na cópia local: remover o repositório precisa bastar para que sumam.
    return Outcome("\n".join(lines), f"Itens em aberto enviados: {count}.")


def _browse(reply: Message, name: str) -> code.Snapshot:
    def beat():
        if not stream.beat(reply.pk):
            raise Refused("Leitura interrompida pelo dono.")

    return code.browse(reply.context, name, beat)


def _outline(paths: list[str], room: int) -> str:
    """Todos os caminhos, se couberem. Senão, as pastas mais fundas viram uma linha com o total."""
    deepest = max((path.count("/") for path in paths), default=0)
    for depth in range(deepest, -1, -1):
        lines = Counter()
        for path in paths:
            parts = path.split("/")
            short = len(parts) - 1 <= depth
            lines[path if short else "/".join(parts[: depth + 1]) + "/"] += 1
        text = "\n".join(
            f"- {line} (arquivos: {count})" if line.endswith("/") else f"- {line}"
            for line, count in sorted(lines.items())
        )
        if len(text) <= room:
            return text
    return text[:room].rpartition("\n")[0] + "\n(lista cortada: peça uma pasta)"


def _project_tree(reply: Message, args: CodeTree) -> Outcome:
    found = _browse(reply, args.repositorio)
    folder = args.pasta.strip("/")
    paths = [p for p in found.files if not folder or p.startswith(folder + "/")]
    if not paths:
        raise Refused("Nenhum arquivo legível aqui.")
    lines = [f"{found.name}, ramo {found.branch}, commit {found.commit[:7]}"]
    lines.append(f"Arquivos{f' em {folder}' if folder else ''}: {len(paths)}")
    if found.truncated:
        lines.append("Atenção: o GitHub cortou a lista. O projeto tem mais arquivos.")
    if found.withheld:
        lines.append(f"Fora da lista, por poderem conter segredo: {found.withheld}")
    about = ""
    readme = next((p for p in sorted(paths) if p.lower() in ("readme.md", "readme")), "")
    if readme:
        text, _ = found.read(readme)
        cut = " (começo)" if len(text) > MAX_README else ""
        about = f"\n\n{readme}{cut}:\n{text[:MAX_README]}" if text else ""
    head = "\n".join(lines) + "\n"
    listed = _outline(paths, MAX_CODE - len(head) - len(about) - 100)
    shown = f"Lista de {len(paths)} arquivos enviada."
    return Outcome(head + listed + about, shown, limit=MAX_CODE)


def _project_files(reply: Message, args: CodeFiles) -> Outcome:
    if args.linha_inicial > 1 and len(args.arquivos) > 1:
        raise Refused("Para continuar um arquivo, peça só ele.")
    found = _browse(reply, args.repositorio)
    wanted = list(dict.fromkeys(path.removeprefix("/") for path in args.arquivos))
    parts, sent = [f"{found.name}, ramo {found.branch}, commit {found.commit[:7]}"], 0
    room = MAX_CODE - 300 * (len(wanted) + 1)
    for position, path in enumerate(wanted):
        text, reason = found.read(path)
        if reason:
            parts.append(f"{path}: não lido, {reason}.")
            continue
        share = room // (len(wanted) - position)  # o que um arquivo curto não usa passa adiante
        lines, taken, size = text.splitlines(), [], 0
        for line in lines[args.linha_inicial - 1 :]:
            if size + len(line) + 1 > share:
                break
            taken.append(line)
            size += len(line) + 1
        room -= size
        last = args.linha_inicial - 1 + len(taken)
        if not taken and last < len(lines):
            parts.append(f"{path}: não lido, a linha {last + 1} é longa demais.")
            continue
        sent += 1
        note = f"linhas {args.linha_inicial} a {last} de {len(lines)}" if lines else "vazio"
        if last < len(lines):
            note += f", cortado: continue com linha_inicial {last + 1}"
        parts.append(f"{path} ({note}):\n" + "\n".join(taken))
    # O código não fica guardado: o que volta à tela é só o que foi pedido e quanto saiu.
    shown = f"Arquivos enviados: {sent} de {len(wanted)}, no commit {found.commit[:7]}."
    return Outcome("\n\n".join(parts), shown, limit=MAX_CODE)


def _to_github(reply, tool, name: str, summary: str, preview: list, **arguments) -> Outcome:
    try:
        repository = github.writable(name)
    except github.Refused as exc:
        raise Refused(str(exc)) from exc
    readers = "privado" if repository.private else "PÚBLICO: qualquer pessoa poderá ler"
    return _propose(
        reply,
        tool,
        {"repositorio": repository.name, "id": repository.github_id, **arguments},
        f"{summary} em {repository.name}",
        [f"Repositório {readers}", *filter(None, preview)],
    )


def _issue(reply: Message, args: NewIssue) -> Outcome:
    return _to_github(
        reply,
        github.CREATE_ISSUE,
        args.repositorio,
        f"Criar a issue {args.titulo}",
        [args.titulo, args.texto],
        titulo=args.titulo,
        texto=args.texto,
    )


def _comment(reply: Message, args: NewComment) -> Outcome:
    found = github.items().filter(repository__name__iexact=args.repositorio, number=args.numero)
    target = found.filter(context=reply.context).first()
    if target is None:
        raise Refused(f"Não há issue nem pull request em aberto com o número {args.numero}.")
    return _to_github(
        reply,
        github.COMMENT,
        args.repositorio,
        f"Comentar em #{args.numero}",
        [str(target), args.texto],
        numero=args.numero,
        texto=args.texto,
    )


def _mcp_results(reply: Message, args) -> Outcome:
    parts = [
        f"{timezone.localtime(item.created_at):%d/%m/%Y %H:%M}, {item.tool} em {item.server_name}: "
        f"{item.get_status_display()}. {item.error}\n{item.result[:3000]}".strip()
        for item in mcp.results(reply.context)
    ]
    return Outcome("\n\n".join(parts), f"Resultados enviados: {len(parts)}.")


def _propose_mcp(reply: Message, tool: ServerTool, arguments: dict) -> Outcome:
    return _propose(
        reply,
        mcp.USE,
        {"ferramenta": str(tool.pk), "definicao": tool.fingerprint, "argumentos": arguments},
        f"Usar {tool} em {tool.server}",
        [
            f"Servidor MCP: {tool.server.url}",
            f"Ferramenta: {tool.name}",
            *mcp.argument_lines(arguments),
        ],
    )


def _has_projects(context: Context) -> bool:
    return github.repositories().filter(context=context).exists()


def _has_calendar(context: Context) -> bool:
    return gcalendar.writable(context).exists()


def _has_notion(context: Context) -> bool:
    return bool(notion.writable(context))


def _has_code(context: Context) -> bool:
    return github.readable(context).exists()


def _can_write(context: Context) -> bool:
    return github.repositories().filter(context=context, can_write=True).exists()


@dataclass(frozen=True)
class ChatTool:
    label: str
    description: str
    arguments: type[_Arguments]
    run: Callable  # (resposta, argumentos) -> Outcome
    proposes: bool = False
    available: Callable = lambda context: True
    remote: bool = False  # chama a rede: roda fora de transação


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
        "Busca trechos nos arquivos e nas páginas do Notion deste contexto, por palavras e por "
        "significado. Use quando os trechos já recebidos não bastarem.",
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
    "remarcar_compromisso": ChatTool(
        "Remarcar compromisso",
        "Prepara a mudança de dia ou horário de um compromisso. Só quando o dono pedir. Se ele não "
        "disse o horário, ou se o nome serve para mais de um, use mesmo assim: o Dephus mostra as "
        "opções para ele escolher.",
        NewTime,
        _reschedule,
        proposes=True,
    ),
    "propor_compromisso_google": ChatTool(
        "Propor compromisso no Google Agenda",
        "Prepara um compromisso em um calendário do Google para o dono aprovar. Só quando o dono "
        "pedir para criar no Google. Não convida ninguém.",
        NewGoogleEvent,
        _google_event,
        proposes=True,
        available=_has_calendar,
    ),
    "propor_pagina_notion": ChatTool(
        "Propor página no Notion",
        "Prepara uma página no Notion para o dono aprovar. Só quando o dono pedir para criar no "
        "Notion.",
        NewPage,
        _notion_page,
        proposes=True,
        available=_has_notion,
    ),
    "ver_usos_mcp": ChatTool(
        "Ver usos de servidores MCP",
        "Mostra a situação e o resultado dos últimos usos de servidores externos aprovados pelo "
        "dono neste contexto.",
        NoArguments,
        _mcp_results,
        available=mcp.has_results,
    ),
    "consultar_github": ChatTool(
        "Consultar GitHub",
        "Lista issues e pull requests em aberto e os resultados dos testes nos repositórios deste "
        "contexto. Traz só títulos, não o texto. Mostra também quais são os repositórios.",
        ProjectQuery,
        _projects,
        available=_has_projects,
    ),
    "ver_projeto_github": ChatTool(
        "Ver projeto no GitHub",
        "Mostra os arquivos e o README de um repositório, no ramo principal. É o primeiro passo "
        "para analisar um projeto.",
        CodeTree,
        _project_tree,
        available=_has_code,
        remote=True,
    ),
    "ler_arquivos_github": ChatTool(
        "Ler arquivos no GitHub",
        "Lê até 6 arquivos de um repositório, no ramo principal. Peça de uma vez os que importam "
        "para a pergunta, e cite o caminho ao falar deles. OCULTO_... marca uma senha ou chave que "
        "está escrita no arquivo e que o Dephus escondeu: aponte o problema, sem usar o marcador.",
        CodeFiles,
        _project_files,
        available=_has_code,
        remote=True,
    ),
    "propor_issue": ChatTool(
        "Propor issue no GitHub",
        "Prepara uma issue para o dono aprovar. Só quando o dono pedir.",
        NewIssue,
        _issue,
        proposes=True,
        available=_can_write,
    ),
    "propor_comentario": ChatTool(
        "Propor comentário no GitHub",
        "Prepara um comentário em uma issue ou pull request para o dono aprovar. Só quando o dono "
        "pedir.",
        NewComment,
        _comment,
        proposes=True,
        available=_can_write,
    ),
}


def _external(tool: ServerTool) -> ToolDefinition:
    notes = [f"Servidor externo {tool.server}.", tool.description]
    if tool.mode == Mode.ASK:
        notes.append("O dono aprova cada uso e o resultado chega depois. Só quando ele pedir.")
    return ToolDefinition(
        name=mcp.public_name(tool),
        description=" ".join(filter(None, notes)),
        parameters_json_schema={k: v for k, v in tool.schema.items() if k != "$schema"},
    )


def _offered(context: Context) -> list[ToolDefinition]:
    found = [
        ToolDefinition(
            name=name,
            description=tool.description,
            parameters_json_schema=tool.arguments.model_json_schema(),
        )
        for name, tool in TOOLS.items()
        if (not tool.proposes or context.autonomy_level >= AutonomyLevel.COPILOT)
        and tool.available(context)
    ]
    found += map(_external, mcp.offered(context))
    return found + [
        ToolDefinition(
            name=SKILL_PREFIX + slug.replace("-", "_"),
            description=header.description,
            parameters_json_schema=manifest.input_schema(header),
        )
        for slug, (_, header) in skills.enabled(context).items()
    ]


def guidance(reply: Message) -> str:
    """O que está desligado, para o chat explicar como ligar em vez de negar que existe."""
    if gate.is_stopped(reply.owner_id):
        return (
            "A parada geral está ativa, então nenhuma ferramenta funciona. Se o pedido depender de "
            "uma, diga isso ao dono."
        )
    if not reply.context.chat_tools:
        return (
            "As ferramentas do chat estão desligadas neste contexto. O Dephus tem tarefas, agenda, "
            "arquivos, Skills, GitHub, Google Agenda, Notion e servidores MCP. Se o pedido "
            "depender de um deles, não diga que a integração não existe: diga que o dono liga em "
            f"Contextos, {reply.context.name}, na opção Ferramentas no chat, e que cada integração "
            "tem a própria tela no menu."
        )
    missing = github.missing(reply.context)
    return " ".join(["Diga só se o pedido depender do GitHub:", *missing]) if missing else ""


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
            if TOOLS[name].remote:
                outcome = TOOLS[name].run(reply, args)
                with data_scope(owner_id, context_id):
                    return _keep(reply, name, label, arguments, True, outcome, started)
            with data_scope(owner_id, context_id):
                outcome = TOOLS[name].run(reply, args)
                return _keep(reply, name, label, arguments, True, outcome, started)
        if name.startswith(mcp.PREFIX):
            given = mcp.parse(arguments)
            with data_scope(owner_id, context_id):
                tool = mcp.find(reply.context, name)
                if tool is None:
                    raise Refused("A ferramenta mudou, foi desligada ou está sem conexão.")
                label = f"{tool} em {tool.server}"
                if tool.mode != Mode.FREE:
                    outcome = _propose_mcp(reply, tool, given)
                    return _keep(reply, name, label, arguments, True, outcome, started)
            # Fora da transação: o servidor pode demorar.
            text, ok = mcp.use(tool, given)
            with data_scope(owner_id, context_id):
                return _keep(reply, name, label, arguments, ok, Outcome(text), started)
        slug = name.removeprefix(SKILL_PREFIX).replace("_", "-")
        label = f"Skill {slug}"
        # Fora da transação: o script pode levar vários segundos.
        outcome = Outcome(skills.use(owner_id, reply.context, slug, json.loads(arguments or "{}")))
    except ValidationError as exc:
        ok, outcome = False, Outcome(f"Argumentos recusados: {manifest.explain(exc)}")
    except Failure as exc:
        hint = " Para abrir o código, o token precisa da permissão Contents, em leitura."
        ok, outcome = False, Outcome(f"{exc}{hint if exc.kind == 'negado' else ''}")
    except (Refused, github.Refused, skills.Invalid, mcp.Refused) as exc:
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
    if len(text) > outcome.limit:
        text = text[: outcome.limit] + "\n(resultado cortado: era maior que o limite)"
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
        options=outcome.options,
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
