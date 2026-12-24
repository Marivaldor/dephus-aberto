"""Decisões do dono sobre uma reunião. Nada sai daqui sem a ata aprovada. `meeting` vem sempre
travada pela requisição."""

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core.db import activate_scope
from apps.knowledge import services as knowledge
from apps.meetings import export, reading, transcript
from apps.meetings.models import ACTIVE, Item, Kind, Meeting, Status, Transcript
from apps.memory import services as memory
from apps.memory.models import Kind as MemoryKind
from apps.memory.models import MemoryItem, Origin
from apps.notion import content as notion_text
from apps.notion import services as notion
from apps.policy import gate
from apps.todo.models import Task

MAX_ITEMS = 300
MAX_READING = 3
ORIGIN = "reuniao"


class Refused(Exception):
    """Pedido que não cabe na situação atual. O texto é mostrado ao dono."""


class Changed(Refused):
    """A ata mudou desde que a tela foi aberta."""


def log(action: str, meeting: Meeting, http=None, **details) -> None:
    """Título, falas e itens não vão para a auditoria."""
    record(
        action,
        request=http,
        user_id=meeting.owner_id,
        context_id=meeting.context_id,
        target=str(meeting.pk),
        details=details,
    )


def _touch(meeting: Meeting) -> None:
    meeting.version += 1
    meeting.save()


def editable(meeting: Meeting) -> None:
    if meeting.status in ACTIVE:
        raise Refused("A IA está organizando a ata. Espere terminar ou interrompa.")
    if meeting.status == Status.APPROVED:
        raise Refused("Esta ata já foi aprovada. Reabra para alterar.")


def create(context, data: dict, http=None) -> Meeting:
    if context.is_blocked:
        raise Refused("Este contexto exige autorização formal antes de guardar reuniões.")
    meeting = Meeting.objects.create(owner_id=context.owner_id, context=context, **data)
    log("reuniao.criada", meeting, http)
    return meeting


def update(meeting: Meeting, data: dict) -> None:
    editable(meeting)
    for name, value in data.items():
        setattr(meeting, name, value)
    _touch(meeting)


def delete(meeting: Meeting, http=None) -> None:
    if meeting.status in ACTIVE:
        raise Refused("Interrompa a leitura e espere a confirmação antes de excluir.")
    log("reuniao.excluida", meeting, http)
    if meeting.document:
        meeting.document.delete()
    meeting.delete()


def import_transcript(meeting: Meeting, name: str, text: str, http=None) -> None:
    """Uma nova transcrição recomeça a leitura e tira os itens que vieram da anterior."""
    editable(meeting)
    try:
        lines = transcript.parse(text)
    except transcript.Unreadable as exc:
        raise Refused(str(exc)) from exc
    remove_transcript(meeting, log_it=False)
    meeting.items.exclude(line=None).delete()
    Transcript.objects.create(
        owner_id=meeting.owner_id,
        context_id=meeting.context_id,
        meeting=meeting,
        name=name[:200],
        lines=lines,
        consent_at=timezone.now(),
    )
    known = {person.casefold() for person in meeting.participants}
    fresh = [n for n in transcript.speakers(lines) if n.casefold() not in known]
    meeting.participants = [*meeting.participants, *fresh][:60]
    meeting.total_lines, meeting.read_lines = len(lines), 0
    meeting.topics, meeting.reason = [], ""
    _touch(meeting)
    log("reuniao.transcricao_importada", meeting, http, falas=len(lines), autorizacao=True)


def remove_transcript(meeting: Meeting, http=None, log_it=True) -> None:
    """Apaga as falas. Os trechos citados na ata ficam, porque são a origem de cada item."""
    if meeting.status in ACTIVE:
        raise Refused("Interrompa a leitura antes de apagar a transcrição.")
    if Transcript.objects.filter(meeting=meeting).delete()[0] and log_it:
        log("reuniao.transcricao_apagada", meeting, http)


def start(meeting: Meeting, budget, http=None) -> None:
    editable(meeting)
    if not Transcript.objects.filter(meeting=meeting).exists():
        raise Refused("Importe a transcrição antes.")
    if meeting.read_lines >= meeting.total_lines:
        raise Refused("A transcrição já foi lida por inteiro.")
    if not (ai := reading.destination(meeting.context))["name"]:
        raise Refused("Escolha um modelo na tela de IA e custos.")
    if not ai["allowed"]:
        raise Refused("A IA externa está bloqueada neste contexto. Você pode escrever a ata.")
    if gate.is_stopped(meeting.owner_id):
        raise Refused("A parada geral está ativa.")
    if Meeting.objects.filter(status__in=ACTIVE).count() >= MAX_READING:
        raise Refused(f"Já há {MAX_READING} atas em andamento. Espere uma terminar.")
    meeting.budget_usd = budget or meeting.budget_usd
    meeting.status, meeting.reason = Status.READING, ""
    meeting.started_at, meeting.finished_at = timezone.now(), None
    meeting.save()
    log("reuniao.ata_iniciada", meeting, http, orcamento_usd=str(meeting.budget_usd))
    reading.dispatch(meeting)


def cancel(meeting: Meeting, http=None) -> None:
    if meeting.status != Status.READING:
        raise Refused("A leitura já terminou ou a interrupção já foi pedida.")
    reading.ask_to_stop(meeting)
    log("reuniao.interrupcao_solicitada", meeting, http)


# Revisão. O dono pode mudar tudo; o trecho de origem nunca muda.


def add_item(meeting: Meeting, data: dict) -> Item:
    editable(meeting)
    if meeting.items.count() >= MAX_ITEMS:
        raise Refused(f"Uma ata tem até {MAX_ITEMS} itens.")
    item = Item.objects.create(
        owner_id=meeting.owner_id, context_id=meeting.context_id, meeting=meeting, **data
    )
    if meeting.status == Status.OPEN:
        meeting.status = Status.REVIEW
    _touch(meeting)
    return item


def change_item(meeting: Meeting, item: Item, data: dict) -> None:
    editable(meeting)
    changed = {name: value for name, value in data.items() if getattr(item, name) != value}
    if not changed:
        return
    for name, value in changed.items():
        setattr(item, name, value)
    item.edited = True
    item.save()
    _touch(meeting)


def remove_item(meeting: Meeting, item: Item) -> None:
    editable(meeting)
    item.delete()
    _touch(meeting)


def approve(meeting: Meeting, seen: int, http=None) -> None:
    editable(meeting)
    if meeting.version != seen:
        raise Changed("A ata mudou desde que você abriu a tela. Confira de novo.")
    if meeting.status != Status.REVIEW or not meeting.items.exists():
        raise Refused("Ainda não há nada para aprovar nesta ata.")
    meeting.status, meeting.approved_at = Status.APPROVED, timezone.now()
    _touch(meeting)
    log("reuniao.ata_aprovada", meeting, http, itens=meeting.items.count())
    if meeting.document:  # a cópia que o dono já tinha guardado acompanha a versão aprovada
        save_file(meeting)


def reopen(meeting: Meeting, http=None) -> None:
    if meeting.status != Status.APPROVED:
        raise Refused("Esta ata não está aprovada.")
    meeting.status, meeting.approved_at = Status.REVIEW, None
    _touch(meeting)
    log("reuniao.ata_reaberta", meeting, http)


# O que a ata aprovada pode gerar. Cada um é um pedido separado do dono.


def _approved(meeting: Meeting) -> None:
    if meeting.status != Status.APPROVED:
        raise Refused("Aprove a ata antes.")


@transaction.atomic
def create_tasks(meeting: Meeting, chosen: list, http=None) -> int:
    _approved(meeting)
    when = timezone.localtime(meeting.starts_at)
    count = 0
    for item in meeting.items.filter(pk__in=chosen, kind=Kind.PENDING, task=None):
        notes = f"Da reunião {meeting.title}, de {when:%d/%m/%Y}."
        if item.due_words and not item.due_date:
            notes += f" Prazo como foi dito: {item.due_words}."
        if item.quote:
            notes += f"\nTrecho: {item.quote}"
        item.task = Task.objects.create(
            owner_id=meeting.owner_id,
            context_id=meeting.context_id,
            title=item.text[:200],
            notes=notes[:2000],
            responsible=item.responsible,
            due_date=item.due_date,
        )
        item.save(update_fields=["task"])
        count += 1
    if count:
        log("reuniao.tarefas_criadas", meeting, http, quantidade=count)
    return count


@transaction.atomic
def save_decisions(meeting: Meeting, chosen: list, http=None) -> int:
    """O dono confirmou cada decisão ao aprovar a ata e de novo ao escolher aqui."""
    _approved(meeting)
    when = timezone.localtime(meeting.starts_at)
    count = 0
    for item in meeting.items.filter(pk__in=chosen, kind=Kind.DECISION, memory=None):
        text = memory.clean(f"{item.text} ({meeting.title}, {when:%d/%m/%Y})")
        if memory.is_known(meeting.context_id, text):
            continue
        item.memory = memory.activate(
            MemoryItem(
                owner_id=meeting.owner_id,
                context_id=meeting.context_id,
                kind=MemoryKind.DECISION,
                text=text,
                origin=Origin.MEETING,
            )
        )
        item.save(update_fields=["memory"])
        count += 1
    if count:
        log("reuniao.decisoes_guardadas", meeting, http, quantidade=count)
    return count


def save_file(meeting: Meeting, http=None) -> None:
    _approved(meeting)
    when = timezone.localtime(meeting.starts_at)
    activate_scope(meeting.owner_id)  # o limite de espaço soma todos os contextos
    try:
        meeting.document = knowledge.store_copy(
            meeting.context,
            meeting.document,
            f"{ORIGIN}:{meeting.pk}",
            export.markdown(meeting),
            origin=ORIGIN,
            name=f"Ata: {meeting.title[:170]}, {when:%d/%m/%Y}",
            url=f"/reunioes/{meeting.pk}",
        )
    except knowledge.Refused as exc:
        raise Refused(str(exc)) from exc
    activate_scope(meeting.owner_id, meeting.context_id)
    meeting.save(update_fields=["document"])
    log("reuniao.ata_guardada", meeting, http)


def propose_page(meeting: Meeting, destination: str, http=None) -> None:
    """Compartilhar sai do Dephus: passa pelo portão, com o texto exato."""
    _approved(meeting)
    source = next((s for s in notion.writable(meeting.context) if str(s.pk) == destination), None)
    if source is None:
        raise Refused("Este destino do Notion não aceita escrita neste contexto.")
    text = notion_text.harmless(export.markdown(meeting))
    if len(text) > notion.MAX_BODY:
        raise Refused("A ata é longa demais para o Notion. Baixe em Markdown.")
    request = gate.propose(
        meeting.context,
        notion.CREATE,
        {"destino": str(source.pk), "titulo": meeting.title, "texto": text},
        summary=f"Criar a página {meeting.title} em {source}"[:300],
        preview=[f"Notion: dentro de {source}", meeting.title, text],
        source=ORIGIN,
        always_ask=True,
    )
    if request is None:
        raise Refused("O nível de autonomia deste contexto não permite preparar ações.")
    log("reuniao.envio_preparado", meeting, http)
