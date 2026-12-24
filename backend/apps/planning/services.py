from datetime import datetime, timedelta

from django.utils import timezone

from apps.agenda.models import Event, between
from apps.audit.services import record
from apps.core.db import activate_scope
from apps.planning import forecast
from apps.planning.document import Document, Invalid, parse
from apps.planning.models import Plan, PlanVersion
from apps.todo.models import Task

MAX_VERSIONS = 200
DONE = "feita"


class Changed(Exception):
    """O plano mudou depois que a tela foi aberta."""


def log(action: str, plan: Plan, http=None, **details) -> None:
    """O conteúdo do plano não vai para a auditoria."""
    record(
        action,
        request=http,
        user_id=plan.owner_id,
        context_id=plan.context_id,
        target=str(plan.pk),
        details=details,
    )


def current(plan: Plan) -> Document:
    return parse(plan.versions.get(number=plan.version).document)


def create(context, title: str, data, http=None) -> Plan:
    document = parse(data)
    plan = Plan.objects.create(owner_id=context.owner_id, context=context, title=title)
    _store(plan, 1, document, "Primeira versão")
    log("plano.criado", plan, http)
    return plan


def _store(plan: Plan, number: int, document: Document, reason: str) -> None:
    PlanVersion.objects.create(
        owner_id=plan.owner_id,
        context_id=plan.context_id,
        plan=plan,
        number=number,
        document=document.dump(),
        reason=reason[:200],
    )


def save(plan: Plan, seen: int, document: Document, reason: str, http=None) -> Plan:
    """`plan` vem travado e `seen` é a versão que estava na tela. A anterior é preservada."""
    if plan.version != seen:
        raise Changed
    if document.dump() == plan.versions.get(number=seen).document:
        return plan
    if plan.versions.count() >= MAX_VERSIONS:
        raise Invalid(f"O plano chegou a {MAX_VERSIONS} versões. Crie um novo a partir dele.")
    plan.version += 1
    _store(plan, plan.version, document, reason)
    kept = {item.id for item in document.items}
    for name in ("progress", "tasks", "blocks"):
        setattr(plan, name, {k: v for k, v in getattr(plan, name).items() if k in kept})
    plan.save()
    log("plano.alterado", plan, http, versao=plan.version)
    return plan


def linked(plan: Plan) -> dict[str, Task]:
    """Tarefas criadas a partir do plano. Uma tarefa excluída deixa de contar."""
    found = {str(task.pk): task for task in Task.objects.filter(pk__in=plan.tasks.values())}
    return {item: found[task] for item, task in plan.tasks.items() if task in found}


def progress(plan: Plan, tasks: dict[str, Task]) -> dict[str, str]:
    """Situação de cada atividade. Com tarefa criada, vale a conclusão da tarefa."""
    result = dict(plan.progress)
    for item, task in tasks.items():
        if task.done_at:
            result[item] = DONE
        elif result.get(item) == DONE:
            del result[item]
    return result


def done(plan: Plan) -> set[str]:
    return {item for item, status in progress(plan, linked(plan)).items() if status == DONE}


def set_progress(plan: Plan, item: str, status: str) -> None:
    if item not in {i.id for i in current(plan).items}:
        raise Invalid("Esta atividade não existe mais no plano.")
    plan.progress = {k: v for k, v in plan.progress.items() if k != item}
    if status != "a-fazer":
        plan.progress[item] = status
    plan.save()
    if task := linked(plan).get(item):
        task.done_at = (task.done_at or timezone.now()) if status == DONE else None
        task.save()


def apply_delay(plan: Plan, seen, target, workdays, chosen: list[str], http=None) -> Plan:
    """Refaz a conta no servidor e grava só o que o dono escolheu."""
    if plan.version != seen:
        raise Changed
    document = current(plan)
    result = forecast.delay(document, done(plan), target, workdays)
    changes = {line["id"]: line for line in result.changes if line["id"] in chosen}
    if len(changes) != len(set(chosen)) or not changes:
        raise Invalid("Escolha ao menos uma das mudanças propostas.")
    for item in document.items:
        if line := changes.get(item.id):
            item.start, item.due = line["start"]["to"], line["due"]["to"]
    names = {part.id: part.title for part in [*document.stages, *document.items]}
    reason = f"Adiamento de {workdays} dia(s) útil(eis): {names[target]}"
    save(plan, seen, parse(document.dump()), reason, http)
    for item, task in linked(plan).items():
        if item in changes:
            task.due_date = changes[item]["due"]["to"]
            task.save()
    return plan


def create_tasks(plan: Plan, seen: int, chosen: list[str], http=None) -> int:
    if plan.version != seen:
        raise Changed
    exists = linked(plan)
    finished = done(plan)
    created = {}
    for item in current(plan).items:
        if item.id not in chosen or item.id in exists or item.id in finished:
            continue
        task = Task.objects.create(
            owner_id=plan.owner_id,
            context_id=plan.context_id,
            title=item.title,
            notes=f"Do plano {plan.title}. {item.criterion}".strip(),
            responsible=item.responsible,
            due_date=item.due,
        )
        created[item.id] = str(task.pk)
    plan.tasks = {**plan.tasks, **created}
    plan.save()
    log("plano.tarefas_criadas", plan, http, quantidade=len(created))
    return len(created)


def _scheduled(plan: Plan) -> dict[str, float]:
    ids = [event for events in plan.blocks.values() for event in events]
    hours = {
        str(event.pk): (event.ends_at - event.starts_at).total_seconds() / 3600
        for event in Event.objects.filter(pk__in=ids)
    }
    return {item: sum(hours.get(e, 0) for e in events) for item, events in plan.blocks.items()}


def _busy(plan: Plan, now: datetime) -> list[tuple[datetime, datetime]]:
    """Horários ocupados em todos os contextos do dono. Nenhum título sai daqui."""
    activate_scope(plan.owner_id)
    found = between(now, now + timedelta(days=60)).filter(busy=True).order_by("starts_at")
    busy = list(found.values_list("starts_at", "ends_at"))
    activate_scope(plan.owner_id, plan.context_id)
    return busy


def propose_blocks(plan: Plan) -> dict:
    now = timezone.now()
    return forecast.work_blocks(current(plan), done(plan), _scheduled(plan), _busy(plan, now), now)


def create_blocks(plan: Plan, seen: int, chosen: list[dict], http=None) -> int:
    """Confere de novo a agenda, que pode ter mudado com a tela aberta."""
    if plan.version != seen:
        raise Changed
    now, finished = timezone.now(), done(plan)
    busy = _busy(plan, now)
    titles = {i.id: i.title for i in current(plan).items if i.id not in finished}
    blocks = {item: list(events) for item, events in plan.blocks.items()}
    for block in chosen:
        item, start, end = block["id"], block["starts_at"], block["ends_at"]
        taken = any(start < busy_to and end > busy_from for busy_from, busy_to in busy)
        if item not in titles or taken or not now <= start < end <= start + forecast.LONGEST:
            raise Changed
        event = Event.objects.create(
            owner_id=plan.owner_id,
            context_id=plan.context_id,
            title=titles[item],
            starts_at=start,
            ends_at=end,
        )
        busy.append((start, end))
        blocks.setdefault(item, []).append(str(event.pk))
    plan.blocks = blocks
    plan.save()
    log("plano.blocos_criados", plan, http, quantidade=len(chosen))
    return len(chosen)


def delete(plan: Plan, http=None) -> None:
    """Tarefas e compromissos já criados continuam: são do dono."""
    log("plano.excluido", plan, http)
    plan.delete()
