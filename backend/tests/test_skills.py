import io
import json
import threading
import zipfile
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.core.db import activate_scope, data_scope
from apps.policy import gate
from apps.skills import manifest, services, tasks
from apps.skills.models import SkillVersion
from apps.skills.templates import TEMPLATES
from tests.test_chat import configure, queue
from tests.test_chat_tools import enable, talk, task

assert queue

URL = "/api/v1/contexts/pessoal/skills"
PRICE, LOAD, MINUTES = TEMPLATES


@pytest.fixture(autouse=True)
def service(monkeypatch, settings):
    """Executor fictício com o protocolo de runner/server.py. O isolamento é testado em runner/."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.seen.append(request)
            scope = {}
            try:
                exec(request["script"], scope)  # noqa: S102 (scripts dos próprios testes)
                answer = {"ok": True, "output": scope["run"](request["input"], request["data"])}
            except Exception as exc:
                answer = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            content = json.dumps(answer | {"ms": 1}).encode()
            self.send_response(503 if self.server.down else 200)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.seen, server.down = [], False
    settings.RUNNER_URL = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


@pytest.fixture(autouse=True)
def testing(monkeypatch):
    jobs = []
    monkeypatch.setattr(tasks.test_version, "delay", lambda *args: jobs.append(args))
    return jobs


def save(browser, skill=PRICE, **changes):
    fields = {k: skill[k] for k in ("document", "script", "tests")}
    return browser.send("post", URL, fields | changes)


def ready(browser, testing, skill=PRICE, **changes):
    """Guarda, testa e ativa."""
    created = save(browser, skill, **changes)
    assert created.status_code == 201, created.content
    while testing:
        tasks.test_version(*testing.pop())
    browser.confirm_code()
    version = created.json()["version"]
    answer = browser.send("post", f"/api/v1/skills/versions/{version}/activate")
    assert answer.status_code == 204, answer.content
    return created.json()


def detail(browser, pk):
    return browser.get(f"/api/v1/skills/{pk}").json()


def use(price=60, name="preco_de_venda"):
    return f'use skill_{name} {{"custo":{price},"margem":30,"taxas":10}}'


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t["name"])
def test_templates_pass_their_own_tests(signed_in, testing, template):
    created = save(signed_in, template).json()
    while testing:
        tasks.test_version(*testing.pop())
    version = detail(signed_in, created["id"])["versions"][0]
    assert version["status"] == "aprovada", version["report"]


def test_only_a_tested_version_can_be_activated_with_second_factor(signed_in, testing, owner):
    created = save(signed_in).json()
    activate = f"/api/v1/skills/versions/{created['version']}/activate"
    assert signed_in.send("post", activate).status_code == 403
    signed_in.confirm_code()
    refused = signed_in.send("post", activate)
    assert refused.status_code == 400 and "testes aprovados" in refused.json()["detail"]
    tasks.test_version(*testing.pop())
    assert signed_in.send("post", activate).status_code == 204
    activate_scope(owner.pk)
    event = AuditEvent.objects.get(action="skill.ativada")
    assert event.details == {"versao": 1, "versao_anterior": None, "permissoes": []}


def test_slow_tests_stop_at_the_total_limit(signed_in, testing, monkeypatch):
    created = save(signed_in).json()
    monkeypatch.setattr(services, "TESTS_SECONDS", -1)
    tasks.test_version(*testing.pop())
    version = detail(signed_in, created["id"])["versions"][0]
    assert version["status"] == "reprovada"
    assert "segundos no total" in version["report"][0]["detail"]


def test_failed_tests_explain_and_can_run_again(signed_in, testing):
    tests = [
        {"name": "errado", "input": {"custo": 1, "margem": 0}, "expect": {"preco": 2, "lucro": 1}},
        {"name": "quebra", "input": {"custo": 1, "margem": 100}, "expect": {}},
        {"name": "tipo", "input": {"custo": "1", "margem": 1}, "expect": {}},
    ]
    created = save(signed_in, tests=tests).json()
    tasks.test_version(*testing.pop())
    version = detail(signed_in, created["id"])["versions"][0]
    assert version["status"] == "reprovada"
    wrong, broken, kind = version["report"]
    assert '"preco": 1.0' in wrong["detail"]
    assert "menos de 100%" in broken["detail"] and "custo" in kind["detail"]
    again = f"/api/v1/skills/versions/{created['version']}/test"
    assert signed_in.send("post", again).status_code == 202 and len(testing) == 1


def test_edit_creates_a_version_and_previous_can_be_restored(signed_in, owner, queue, testing):
    configure(owner)
    enable(owner)
    first = ready(signed_in, testing)
    script = 'def run(entrada, dados):\n    return {"preco": 1, "lucro": 0}\n'
    tests = [{"name": "um", "input": {"custo": 1, "margem": 1}, "expect": {"preco": 1, "lucro": 0}}]
    saved = save(signed_in, script=script, tests=tests).json()
    assert saved["id"] == first["id"]
    # A versão nova só vale depois de testada e ativada.
    assert '"preco": 100.0' in talk(signed_in, queue, use())["tools"][0]["result"]
    tasks.test_version(*testing.pop())
    signed_in.confirm_code()
    signed_in.send("post", f"/api/v1/skills/versions/{saved['version']}/activate")
    assert '"preco": 1.0' in talk(signed_in, queue, use())["tools"][0]["result"]
    signed_in.send("post", f"/api/v1/skills/versions/{first['version']}/activate")
    assert '"preco": 100.0' in talk(signed_in, queue, use())["tools"][0]["result"]
    assert detail(signed_in, first["id"])["active"] == 1


def test_disabled_deleted_or_stopped_skill_does_not_run(signed_in, owner, queue, testing, service):
    configure(owner)
    enable(owner)
    skill = ready(signed_in, testing)
    service.seen.clear()
    signed_in.send("post", f"/api/v1/skills/{skill['id']}/disable")
    assert not talk(signed_in, queue, use())["tools"][0]["ok"]
    signed_in.confirm_code()
    signed_in.send("post", f"/api/v1/skills/versions/{skill['version']}/activate")
    with data_scope(owner.pk):
        gate.stop(owner.pk)
    assert talk(signed_in, queue, use())["tools"] == []
    signed_in.confirm_code()
    assert signed_in.send("delete", f"/api/v1/skills/{skill['id']}").status_code == 204
    assert not service.seen


def test_script_receives_only_permitted_data(signed_in, owner, queue, testing, service):
    configure(owner)
    context = enable(owner)
    task(owner, context, "Atrasada", due_date="2026-01-01")
    ready(signed_in, testing, LOAD)
    ready(signed_in, testing)
    reply = talk(signed_in, queue, 'use skill_carga_da_semana {"hoje":"2026-03-02"}')
    assert "Atrasada" in reply["tools"][0]["result"]
    assert service.seen[-1]["data"]["tarefas"][0]["titulo"] == "Atrasada"
    talk(signed_in, queue, use())
    assert service.seen[-1]["data"] == {}
    # Os testes rodam só com os dados escritos neles.
    save(signed_in, LOAD)
    tasks.test_version(*testing.pop())
    assert "Atrasada" not in json.dumps(service.seen[-1])


def test_skill_belongs_to_its_context(signed_in, owner, other_user, queue, testing):
    configure(owner)
    enable(owner, "empresa")
    ready(signed_in, testing)
    reply = talk(signed_in, queue, use(), context="empresa")
    assert not reply["tools"][0]["ok"]
    activate_scope(other_user.pk)
    assert not SkillVersion.objects.exists()


def test_instructions_only_skill_returns_its_text(signed_in, owner, queue, testing):
    configure(owner)
    enable(owner)
    ready(signed_in, testing, MINUTES)
    reply = talk(signed_in, queue, "use skill_ata_de_reuniao {}")
    assert "Monte a ata" in reply["tools"][0]["result"]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ('return {"preco": "caro", "lucro": 1}', "Saída: preco"),
        ('return {"preco": 1}', "lucro"),
        ('return {"preco": 1, "lucro": 1, "extra": 1}', "extra"),
        ("return 5", "Saída"),
        ("raise ValueError('x' * 5000)", "O script falhou"),
        ('return {"preco": 1, "lucro": "\\x00"}', "caracteres"),
    ],
)
def test_bad_output_is_refused(signed_in, owner, queue, testing, body, expected):
    configure(owner)
    enable(owner)
    skill = ready(signed_in, testing)
    with data_scope(owner.pk):
        script = f"def run(entrada, dados):\n    {body}\n"
        SkillVersion.objects.filter(pk=skill["version"]).update(script=script)
    call = talk(signed_in, queue, use())["tools"][0]
    assert not call["ok"] and expected in call["result"]


def test_runner_down_keeps_test_waiting_and_sweep_retries(
    signed_in, owner, queue, testing, service
):
    configure(owner)
    enable(owner)
    ready(signed_in, testing)
    service.down = True
    call = talk(signed_in, queue, use())["tools"][0]
    assert not call["ok"] and "não respondeu" in call["result"]
    created = save(signed_in).json()
    tasks.test_version(*testing.pop())
    tasks.sweep()
    assert not testing  # ainda é cedo
    with data_scope(owner.pk):
        SkillVersion.objects.filter(pk=created["version"]).update(
            queued_at=timezone.now() - timedelta(minutes=5)
        )
    service.down = False
    tasks.sweep()
    tasks.test_version(*testing.pop())
    assert detail(signed_in, created["id"])["versions"][0]["status"] == "aprovada"
    with data_scope(owner.pk):
        SkillVersion.objects.filter(pk=created["version"]).update(
            status="testando", queued_at=timezone.now() - timedelta(hours=1)
        )
    tasks.sweep()
    assert detail(signed_in, created["id"])["versions"][0]["status"] == "reprovada"


HEAD = "---\nname: teste\ndescription: Uma descrição qualquer.\n"


@pytest.mark.parametrize(
    ("document", "expected"),
    [
        ("sem cabeçalho", "precisa começar"),
        ("---\nname: [\n---\nx", "perto da linha"),
        (HEAD + "a: &a [1]\nb: *a\n---\nx", "âncoras"),
        (HEAD + "rede: true\n---\nx", "rede"),
        (HEAD + "permissions: [internet]\n---\nx", "permissions"),
        (HEAD + "dependencies: [requests]\n---\nx", "biblioteca padrão"),
        (HEAD + "inputs:\n  Valor: {type: number}\n---\nx", "inputs"),
        (HEAD + "metadata: {d: 2026-01-01}\n---\nx", "valor que não é aceito"),
        (HEAD + "metadata: !!python/object/apply:os.system [id]\n---\nx", "erro perto"),
        (HEAD.replace("teste", "../x") + "---\nx", "name"),
        (HEAD + "---\n", "instruções"),
        (HEAD + "permissions: [tarefas]\n---\nx", "só valem para uma Skill com script"),
    ],
)
def test_invalid_documents_are_explained(signed_in, document, expected):
    answer = signed_in.send("post", URL, {"document": document})
    assert answer.status_code == 400 and expected in answer.json()["detail"], answer.content


def test_script_needs_outputs_and_tests(signed_in):
    assert "pelo menos um teste" in save(signed_in, tests=[]).json()["detail"]
    data = [{"name": "x", "input": {}, "data": {"agenda": []}, "expect": {}}]
    assert "permissão agenda" in save(signed_in, tests=data).json()["detail"]


def test_field_names_do_not_collide_with_python(signed_in):
    header = "inputs:\n  copy: {type: text, options: [a, b]}\n  json: {type: date}\n---\nx"
    parsed = manifest.parse(HEAD + header)[0]
    schema = manifest.input_schema(parsed)
    assert set(schema["properties"]) == {"copy", "json"}
    entry = {"copy": "a", "json": "2026-01-02"}
    assert manifest.check(parsed.inputs, entry, "Entrada") == entry
    with pytest.raises(manifest.Invalid):
        manifest.check(parsed.inputs, entry | {"copy": "c"}, "Entrada")


def upload(browser, files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        for name, content in files.items():
            package.writestr(name, content)
    file = SimpleUploadedFile("skill.zip", buffer.getvalue())
    return browser.client.post(f"{URL}/import", {"file": file}, headers=browser._headers())


def test_package_goes_out_and_comes_back(signed_in, testing):
    created = save(signed_in).json()
    package = signed_in.get(f"/api/v1/skills/versions/{created['version']}/package")
    with zipfile.ZipFile(io.BytesIO(package.content)) as content:
        files = {f"pasta/{name}": content.read(name) for name in content.namelist()}
    assert upload(signed_in, files).status_code == 201
    first, second = detail(signed_in, created["id"])["versions"]
    assert all(first[k] == second[k] for k in ("document", "script", "tests"))
    assert len(testing) == 2  # importar não dispensa os testes nem ativa
    assert detail(signed_in, created["id"])["enabled"] is False


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"SKILL.md": MINUTES["document"], "../../etc/x": "1"}, "não é aceito"),
        ({"SKILL.md": MINUTES["document"], "scripts/instalar.sh": "1"}, "não é aceito"),
        ({"scripts/main.py": "1"}, "não tem SKILL.md"),
        ({"SKILL.md": "x" * 30_000_000}, "grande demais"),
        ({"SKILL.md": MINUTES["document"], "tests/cases.json": "{"}, "válido"),
        ({"SKILL.md": b"\xff\xfe"}, "válido"),
    ],
)
def test_bad_packages_are_refused(signed_in, files, expected):
    answer = upload(signed_in, files)
    assert answer.status_code == 400 and expected in answer.json()["detail"]


def test_versions_are_isolated_in_the_api(signed_in, owner, other_user, testing):
    with data_scope(other_user.pk):
        from apps.contexts.models import Context
        from apps.skills import services

        context = Context.objects.get(slug="pessoal")
        version = services.save(context, MINUTES["document"], "", [])
    for path in (f"skills/{version.skill_id}", f"skills/versions/{version.pk}/package"):
        assert signed_in.get(f"/api/v1/{path}").status_code == 404
