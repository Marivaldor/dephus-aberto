"""Decisões do dono sobre uma correção. Cada permissão é um pedido separado: analisar, alterar a
cópia, enviar o ramo e abrir o pull request. `fix` vem sempre travada pela requisição."""

from django.utils import timezone

from apps.audit.services import record
from apps.coding import checks, project, work
from apps.coding.models import ACTIVE, Fix, Status, Workspace
from apps.github import code
from apps.github import services as github
from apps.github.models import Kind, Purpose
from apps.github.models import Status as SubmissionStatus
from apps.policy import gate

MAX_ACTIVE = 2
MAX_STORED = 30
ORIGIN = "correcao"


class Refused(Exception):
    """Pedido que não cabe na situação atual. O texto é mostrado ao dono."""


class Changed(Refused):
    """As alterações mudaram desde que a tela foi aberta."""


def log(action: str, fix: Fix, http=None, **details) -> None:
    """Título, código e texto da issue não vão para a auditoria."""
    record(
        action,
        request=http,
        user_id=fix.owner_id,
        context_id=fix.context_id,
        target=str(fix.pk),
        details=details,
    )


def _may_start(context) -> None:
    if context.is_blocked:
        raise Refused("Este contexto exige autorização formal antes de guardar código.")
    if not (ai := work.destination(context))["name"]:
        raise Refused("Escolha um modelo na tela de IA e custos.")
    if not ai["allowed"]:
        raise Refused("A IA externa está bloqueada neste contexto.")
    if gate.is_stopped(context.owner_id):
        raise Refused("A parada geral está ativa.")
    if Fix.objects.filter(status__in=ACTIVE).count() >= MAX_ACTIVE:
        raise Refused(f"Já há {MAX_ACTIVE} correções em andamento. Espere uma terminar.")


def create(context, data: dict, http=None) -> Fix:
    """Começa a análise. `package` é um .zip; `repository` e `issue` vêm do GitHub."""
    _may_start(context)
    if Fix.objects.count() >= MAX_STORED:
        raise Refused(f"Há {MAX_STORED} correções guardadas. Exclua as que não usa mais.")
    package, name, issue = data.get("package"), data.get("repository"), data.get("issue")
    repository, found = None, None
    if package:
        try:
            found = project.from_zip(package.read())
        except project.Refused as exc:
            raise Refused(str(exc)) from exc
    else:
        repository = github.repositories().filter(context=context, pk=name).first()
        if repository is None:
            raise Refused("Este repositório não está neste contexto.")
        known = github.items().filter(repository=repository, number=issue, kind=Kind.ISSUE)
        if issue and not known.exists():
            raise Refused("Esta issue não está aberta no repositório.")
    fix = Fix.objects.create(
        owner_id=context.owner_id,
        context=context,
        title=data.get("title") or f"Issue #{issue}",
        problem=data.get("problem", ""),
        repository=repository,
        source=repository.name if repository else package.name[:200],
        issue=issue,
        budget_usd=data["budget_usd"],
        started_at=timezone.now(),
    )
    if found:
        Workspace.objects.create(
            owner_id=context.owner_id,
            context=context,
            fix=fix,
            files=found["files"],
            skipped=found["skipped"],
        )
    log("correcao.analise_iniciada", fix, http, orcamento_usd=str(fix.budget_usd))
    work.dispatch(fix)
    return fix


def _start(fix: Fix, status: Status) -> None:
    fix.status, fix.reason = status, ""
    fix.started_at, fix.finished_at = timezone.now(), None
    fix.save()
    work.dispatch(fix)


def authorize(fix: Fix, guidance: str, budget, http=None) -> None:
    """Libera a edição, só na cópia. Também pede uma nova rodada depois da revisão."""
    if fix.status in ACTIVE:
        raise Refused("Já há um trabalho em andamento.")
    if not fix.plan:
        raise Refused("A análise ainda não terminou.")
    _may_start(fix.context)
    fix.guidance, fix.rounds = guidance, 0
    fix.budget_usd = budget or fix.budget_usd
    log("correcao.edicao_autorizada", fix, http, orcamento_usd=str(fix.budget_usd))
    _start(fix, Status.EDITING)


def analyze_again(fix: Fix, budget, http=None) -> None:
    if fix.status != Status.STOPPED or fix.plan:
        raise Refused("Só uma análise que parou pode ser repetida.")
    _may_start(fix.context)
    fix.budget_usd = budget or fix.budget_usd
    log("correcao.analise_iniciada", fix, http, orcamento_usd=str(fix.budget_usd))
    _start(fix, Status.ANALYZING)


def cancel(fix: Fix, http=None) -> None:
    if fix.status not in (Status.ANALYZING, Status.EDITING):
        raise Refused("O trabalho já terminou ou a interrupção já foi pedida.")
    work.ask_to_stop(fix)
    log("correcao.interrupcao_solicitada", fix, http)


def delete(fix: Fix, http=None) -> None:
    if fix.status in ACTIVE:
        raise Refused("Interrompa o trabalho e espere a confirmação antes de excluir.")
    log("correcao.excluida", fix, http)
    fix.delete()


def patch(fix: Fix) -> str:
    workspace = fix.workspace
    return project.diff(workspace.files, workspace.changes, workspace.modes)


def branch(fix: Fix) -> str:
    """Um nome por versão das alterações: um ramo enviado nunca é reescrito."""
    return f"dephus/{fix.pk.hex[:10]}-{fix.version}"


def sent_branch(fix: Fix):
    rows = code.submissions(str(fix.pk)).filter(purpose=Purpose.BRANCH)
    return rows.filter(status=SubmissionStatus.SENT, title=branch(fix)).first()


def has_pull(fix: Fix) -> bool:
    """Se o ramo desta versão já tem pull request, aberto ou a caminho."""
    if not (sent := sent_branch(fix)):
        return False
    rows = code.submissions(str(fix.pk)).filter(purpose=Purpose.PULL)
    failed = [SubmissionStatus.FAILED, SubmissionStatus.CANCELLED]
    return rows.filter(created_at__gt=sent.created_at).exclude(status__in=failed).exists()


def _review(fix: Fix, seen: int):
    if fix.version != seen:
        raise Changed("As alterações mudaram desde que você abriu a tela. Confira de novo.")
    if fix.status != Status.REVIEW or not fix.workspace.changes:
        raise Refused("Não há alterações prontas para enviar.")
    if fix.repository is None:
        raise Refused("Este projeto não veio do GitHub. Baixe as alterações.")
    try:
        return code.pushable(fix.repository.name)
    except github.Refused as exc:
        raise Refused(str(exc)) from exc


def _summary(fix: Fix) -> str:
    result = checks.verdict(fix.before, fix.after)["text"]
    return f"{fix.explanation}\n\nTestes no Dephus: {result}".strip()


def _propose(fix: Fix, tool: str, summary: str, preview: list[str], http, **arguments) -> None:
    request = gate.propose(
        fix.context,
        tool,
        {
            "repositorio": fix.repository.name,
            "id": fix.repository.github_id,
            "referencia": str(fix.pk),
            **arguments,
        },
        summary=summary[:300],
        preview=preview,
        source=ORIGIN,
        always_ask=True,
    )
    if request is None:
        raise Refused("O nível de autonomia deste contexto não permite preparar ações.")
    log("correcao.envio_preparado", fix, http, tipo=tool)


def propose_branch(fix: Fix, seen: int, message: str, http=None) -> None:
    repository = _review(fix, seen)
    if sent_branch(fix):
        raise Refused("Este ramo já está no GitHub.")
    workspace, text = fix.workspace, patch(fix)
    if len(text) > project.MAX_DIFF:
        raise Refused("As alterações são grandes demais para revisar aqui. Baixe o arquivo.")
    name = branch(fix)
    files = {
        path: {"texto": new, "modo": workspace.modes.get(path, "100644")}
        for path, new in workspace.changes.items()
    }
    _propose(
        fix,
        code.PUSH,
        f"Enviar o ramo {name} a {repository.name}",
        [
            f"Repositório {repository.name}, ramo novo {name}, a partir de {fix.base['branch']}",
            f"Mensagem: {message}",
            *project.warnings(workspace.files, workspace.changes),
            text,
        ],
        http,
        base=fix.base,
        ramo=name,
        mensagem=message,
        arquivos=files,
    )


def propose_pull(fix: Fix, seen: int, title: str, http=None) -> None:
    repository = _review(fix, seen)
    if not sent_branch(fix):
        raise Refused("Envie o ramo antes.")
    if has_pull(fix):
        raise Refused("Este ramo já tem um pull request.")
    link = f"Referente à issue #{fix.issue}.\n\n" if fix.issue else ""
    text, name = link + _summary(fix), branch(fix)
    _propose(
        fix,
        code.PULL,
        f"Abrir pull request em {repository.name}",
        [f"De {name} para {fix.base['branch']}, em {repository.name}", title, text],
        http,
        ramo=name,
        base=fix.base["branch"],
        titulo=title,
        texto=text,
    )
