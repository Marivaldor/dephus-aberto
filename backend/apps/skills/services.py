import json
import math
import time

from django.db import connection, transaction
from django.db.models import Max
from django.utils import timezone

from apps.audit.services import record
from apps.core.db import data_scope
from apps.policy.gate import is_stopped
from apps.skills import data, manifest, runner
from apps.skills.manifest import Invalid
from apps.skills.models import Skill, SkillVersion, Status

MAX_SKILLS = 30  # por contexto
MAX_ENABLED = 12  # cada Skill ligada aumenta o texto enviado ao modelo
MAX_VERSIONS = 50
TESTS_SECONDS = 90  # menos que tasks.RETRY_AFTER, para a varredura não repetir testes em curso


def log(action: str, skill: Skill, http=None, **details) -> None:
    record(
        action,
        request=http,
        user_id=skill.owner_id,
        context_id=skill.context_id,
        target=str(skill.pk),
        details=details,
    )


def _lock(context) -> None:
    """Dois envios ao mesmo tempo não passam juntos pelos limites nem repetem o número."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"skills:{context.pk}"]
        )


def save(context, document: str, script: str, tests, http=None) -> SkillVersion:
    """Guarda uma versão nova, sem ativá-la, e agenda os testes."""
    document, script = (text.replace("\r\n", "\n") for text in (document, script))
    header, instructions = manifest.parse(document)
    cases = manifest.parse_tests(tests, header)
    if len(script) > manifest.MAX_SCRIPT:
        raise Invalid(f"O script passa de {manifest.MAX_SCRIPT} caracteres.")
    if "\\u0000" in json.dumps([document, script, cases]):
        raise Invalid("O conteúdo tem caracteres que não são aceitos.")
    if script.strip():
        if not header.outputs:
            raise Invalid("Uma Skill com script precisa declarar as saídas em outputs.")
        if not cases:
            raise Invalid("Uma Skill com script precisa de pelo menos um teste.")
    elif cases or header.outputs or header.permissions:
        raise Invalid("Testes, saídas e permissões só valem para uma Skill com script.")
    elif not instructions:
        raise Invalid("Escreva as instruções da Skill ou um script.")
    _lock(context)
    skill = Skill.objects.filter(context=context, slug=header.name).first()
    common = {"owner_id": context.owner_id, "context": context}
    if skill is None:
        if Skill.objects.filter(context=context).count() >= MAX_SKILLS:
            raise Invalid(f"Este contexto já tem {MAX_SKILLS} Skills.")
        skill = Skill.objects.create(slug=header.name, **common)
        log("skill.criada", skill, http)
    if skill.versions.count() >= MAX_VERSIONS:
        raise Invalid(f"A Skill já tem {MAX_VERSIONS} versões. Exclua-a ou use outro nome.")
    number = (skill.versions.aggregate(last=Max("number"))["last"] or 0) + 1
    version = SkillVersion.objects.create(
        skill=skill,
        number=number,
        document=document,
        script=script if script.strip() else "",
        tests=cases,
        status=Status.TESTING if script.strip() else Status.APPROVED,
        queued_at=timezone.now(),
        **common,
    )
    log("skill.versao_criada", skill, http, versao=number)
    if version.script:
        schedule(version)
    return version


def schedule(version: SkillVersion) -> None:
    from apps.skills.tasks import test_version

    args = (str(version.owner_id), str(version.context_id), str(version.pk))
    transaction.on_commit(lambda: test_version.delay(*args))


def test_again(version: SkillVersion) -> bool:
    if version.status != Status.REJECTED:
        return False
    version.status, version.report, version.queued_at = Status.TESTING, [], timezone.now()
    version.save()
    schedule(version)
    return True


def activate(version: SkillVersion, http=None) -> None:
    """Também serve para voltar a uma versão anterior."""
    if version.status != Status.APPROVED:
        raise Invalid("Só uma versão com todos os testes aprovados pode ser ativada.")
    header, _ = manifest.parse(version.document)  # o formato pode ter mudado desde então
    skill = version.skill
    _lock(version.context)
    others = Skill.objects.filter(context=version.context, enabled=True).exclude(pk=skill.pk)
    if others.count() >= MAX_ENABLED:
        raise Invalid(f"Já há {MAX_ENABLED} Skills ligadas neste contexto. Desligue uma.")
    before = skill.active and skill.active.number
    skill.active, skill.enabled = version, True
    skill.save()
    log(
        "skill.ativada",
        skill,
        http,
        versao=version.number,
        versao_anterior=before,
        permissoes=header.permissions,
    )


def disable(skill: Skill, http=None) -> None:
    skill.enabled = False
    skill.save()
    log("skill.desligada", skill, http)


# Execução


def enabled(context) -> dict[str, tuple[SkillVersion, manifest.Manifest]]:
    """Versões ativas das Skills ligadas, pelo nome. Ignora as que não valem mais."""
    found = {}
    for skill in Skill.objects.filter(context=context, enabled=True).select_related("active"):
        if skill.active is None or skill.active.status != Status.APPROVED:
            continue
        try:
            found[skill.slug] = skill.active, manifest.parse(skill.active.document)[0]
        except Invalid:
            continue
    return found


def use(owner_id, context, slug: str, entry: dict) -> str:
    """Roda a versão ativa. O script recebe só a entrada e os dados que ela pode ler."""
    with data_scope(owner_id, context.pk):
        if is_stopped(owner_id):
            raise Invalid("A parada geral está ativa.")
        if (found := enabled(context).get(slug)) is None:
            raise Invalid("Esta Skill não está ligada.")
        version, header = found
        entry = manifest.check(header.inputs, entry, "Entrada")
        allowed = data.collect(context, header.permissions)
    if not version.script:
        return manifest.parse(version.document)[1]
    try:
        output = _run(version, header, entry, allowed)
    except runner.Unavailable as exc:
        raise Invalid("O executor de Skills não respondeu. Tente mais tarde.") from exc
    return json.dumps(output, ensure_ascii=False)


def _run(version: SkillVersion, header, entry: dict, allowed: dict) -> dict:
    result = runner.execute(version.script, entry, allowed)
    if not result["ok"]:
        raise Invalid(f"O script falhou: {result['error']}")
    return manifest.check(header.outputs, result["output"], "Saída")


def _same(got, expected) -> bool:
    if isinstance(got, bool) or isinstance(expected, bool):
        return got is expected
    if isinstance(got, int | float) and isinstance(expected, int | float):
        return math.isclose(got, expected, rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(got, dict) and isinstance(expected, dict):
        return got.keys() == expected.keys() and all(_same(got[k], expected[k]) for k in got)
    if isinstance(got, list) and isinstance(expected, list):
        return len(got) == len(expected) and all(map(_same, got, expected))
    return got == expected


def run_tests(version: SkillVersion) -> tuple[Status, list[dict]]:
    """Roda cada caso no executor. Só dados do próprio teste, nunca os do dono."""
    header, _ = manifest.parse(version.document)
    report = []
    deadline = time.monotonic() + TESTS_SECONDS
    for case in version.tests:
        line = {"name": case["name"], "ok": False, "detail": ""}
        report.append(line)
        if time.monotonic() > deadline:
            line["detail"] = f"Os testes passaram de {TESTS_SECONDS} segundos no total."
            continue
        try:
            entry = manifest.check(header.inputs, case["input"], "Entrada")
            given = {name: case["data"].get(name, []) for name in header.permissions}
            output = _run(version, header, entry, given)
        except Invalid as exc:
            line["detail"] = str(exc)[:600]
        else:
            # Campos opcionais ausentes voltam como nulos.
            wanted = dict.fromkeys(header.outputs) | case["expect"]
            line["ok"] = _same(output, wanted)
            if not line["ok"]:
                got = json.dumps(output, ensure_ascii=False)
                line["detail"] = f"O script devolveu {got}"[:600]
    passed = all(line["ok"] for line in report)
    return Status.APPROVED if passed else Status.REJECTED, report
