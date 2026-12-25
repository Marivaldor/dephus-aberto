import json
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.core.cache import cache
from django.db import connection as database
from django.utils import timezone

from apps.ai.models import AISettings
from apps.audit.models import AuditEvent
from apps.automations import reports
from apps.briefing import services as briefing
from apps.briefing.models import BriefingItem, Section
from apps.chat import tasks as chat_tasks
from apps.chat import tools as tools_of_chat
from apps.chat.models import Message
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import activate_scope, data_scope
from apps.github import client, outbox, services, simulated, sync, tasks
from apps.github.models import (
    Check,
    Connection,
    Item,
    Repository,
    State,
    Status,
    Submission,
)
from apps.heartbeat import engine
from apps.heartbeat.models import Signal
from apps.notifications.models import Notification, NotificationSettings
from apps.operations.readers import READERS
from apps.policy import gate, tools
from apps.policy.models import ActionRequest, ToolAuthorization
from apps.policy.models import Status as ActionStatus
from apps.policy.tasks import execute_action
from tests.test_chat import FLUENT

TOKEN = "github_pat_" + "a1B2" * 10
REFUSED = "github_pat_RECUSADO" + "a" * 20
URL = "/api/v1/github"
APP, SITE = "exemplo/aplicativo", "exemplo/site"


@pytest.fixture(autouse=True)
def fast(monkeypatch, settings, owner):
    settings.AI_SIMULATED = True
    monkeypatch.setattr(outbox, "PACE", 0)
    monkeypatch.setattr(tasks.run, "delay", lambda *args: None)
    activate_scope(owner.pk)
    NotificationSettings.objects.create(
        owner=owner, quiet_start="00:00", quiet_end="00:00", daily_limit=100
    )


@pytest.fixture
def approved(monkeypatch):
    jobs = []
    monkeypatch.setattr(execute_action, "delay", lambda *args: jobs.append(args))
    return jobs


@pytest.fixture
def queue(monkeypatch):
    jobs = []
    monkeypatch.setattr(chat_tasks.generate_reply, "delay", lambda *args: jobs.append(args))
    return jobs


def cycle(owner):
    sync.run(owner.pk)
    activate_scope(owner.pk)


def connection():
    return Connection.objects.get()


def connect(browser, owner, token=TOKEN):
    browser.confirm_code()
    answer = browser.send("put", URL, {"token": token})
    assert answer.status_code == 200, answer.content
    cycle(owner)


def choose(browser, owner, number=501, context="desenvolvimento", write=False):
    answer = browser.send("post", f"{URL}/repositories", {"id": number, "context": context})
    assert answer.status_code == 200, answer.content
    activate_scope(owner.pk)
    found = Repository.objects.get(github_id=number)
    if write:
        path = f"{URL}/repositories/{found.pk}"
        assert browser.send("patch", path, {"can_write": True}).status_code == 200
    cycle(owner)
    found.refresh_from_db()
    return found


@pytest.fixture
def repository(signed_in, owner):
    connect(signed_in, owner)
    return choose(signed_in, owner, write=True)


def again(owner):
    """Antecipa tudo o que estava marcado para depois."""
    Repository.objects.update(next_at=None)
    Connection.objects.update(retry_at=None)
    Submission.objects.update(retry_at=None)
    cycle(owner)


def submit(repository, text="Texto", number=None):
    arguments = {"repositorio": repository.name, "id": repository.github_id, "texto": text}
    if number:
        services.queue_comment(repository.context, {**arguments, "numero": number})
    else:
        services.queue_issue(repository.context, {**arguments, "titulo": "Nova"})
    return Submission.objects.latest("created_at")


def posted() -> list:
    """O que existe de fato do outro lado."""
    state = simulated.load()
    created = [i for rows in state["issues"].values() for i in rows if "dephus:" in i["body"]]
    return [*created, *state["comments"]]


# Conexão


def test_token_needs_recent_second_factor_and_the_restricted_kind(signed_in, owner):
    assert signed_in.send("put", URL, {"token": TOKEN}).status_code in (200, 403)
    signed_in.confirm_code()
    for wrong in ("ghp_" + "a" * 36, "", "github_pat_curto", TOKEN + "\r\nX: 1"):
        assert signed_in.send("put", URL, {"token": wrong}).status_code == 400


def test_connection_is_checked_and_the_token_never_shows(signed_in, owner):
    connect(signed_in, owner)
    answer = signed_in.get(URL)
    data = answer.json()
    assert (data["state"], data["login"], data["simulated"]) == ("conectado", simulated.LOGIN, True)
    assert [r["name"] for r in data["available"]] == [APP, SITE]
    assert TOKEN not in answer.content.decode()
    activate_scope(owner.pk)
    assert TOKEN not in connection().token
    assert not any(TOKEN in str(e.details) for e in AuditEvent.objects.all())
    assert not Item.objects.exists()  # nada é lido antes da escolha


def test_refused_token_suspends_until_the_owner_acts(signed_in, owner, monkeypatch):
    connect(signed_in, owner, REFUSED)
    assert connection().state == State.BLOCKED and "token" in connection().error
    monkeypatch.setattr(client.Client, "_send", lambda *args: pytest.fail("não devia chamar"))
    cycle(owner)
    engine.collect(owner.pk)
    activate_scope(owner.pk)
    assert Signal.objects.get(collector="github-conexao").title == "GitHub suspenso"
    assert signed_in.send("post", f"{URL}/retry").status_code == 200
    activate_scope(owner.pk)
    assert connection().state == State.CHECKING


def test_expired_token_during_use_keeps_queue_and_repositories(owner, repository):
    item = submit(repository)
    simulated.fail("chave")
    again(owner)
    item.refresh_from_db()
    assert connection().state == State.BLOCKED
    assert item.status == Status.QUEUED and not posted()
    services.retry(connection())
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and len(posted()) == 1


def test_another_account_does_not_inherit_the_repositories(signed_in, owner, repository):
    signed_in.confirm_code()
    simulated.change(login="outra-conta")
    assert signed_in.send("put", URL, {"token": TOKEN}).status_code == 200
    cycle(owner)
    assert connection().login == "outra-conta"
    assert not Repository.objects.exists() and not Item.objects.exists()


# Repositórios e isolamento


def test_repository_belongs_to_a_single_context(signed_in, owner, repository):
    body = {"id": 501, "context": "pessoal"}
    assert signed_in.send("post", f"{URL}/repositories", body).status_code == 400
    assert signed_in.send("post", f"{URL}/repositories", body | {"id": 999}).status_code == 400
    activate_scope(owner.pk)
    other = Context.objects.get(slug="pessoal")
    with data_scope(owner.pk, other.pk):
        assert not Repository.objects.exists() and not Item.objects.exists()
    with data_scope(owner.pk, repository.context_id):
        assert Item.objects.count() == 3


def test_context_without_formal_authorization_is_closed(signed_in, owner):
    connect(signed_in, owner)
    body = {"id": 501, "context": "profissional"}
    answer = signed_in.send("post", f"{URL}/repositories", body)
    assert answer.status_code == 400 and "autorização formal" in answer.json()["detail"]


def test_lost_authorization_stops_reading_showing_and_writing(signed_in, owner, repository):
    item = submit(repository)
    Context.objects.filter(pk=repository.context_id).update(requires_authorization=True)
    simulated.add_issue("Depois da retirada")
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.CANCELLED and not posted()
    assert not Item.objects.filter(title="Depois da retirada").exists()
    assert not services.items().exists() and not services.failing().exists()
    shown = signed_in.get(URL).json()["repositories"][0]
    assert shown["blocked"] and shown["issues"] == 0 and shown["checks"] == []
    assert signed_in.get(f"{URL}/repositories/{repository.pk}").json() == []


def test_other_user_sees_nothing(owner, other_user, repository):
    activate_scope(other_user.pk)
    assert not Connection.objects.exists() and not Repository.objects.exists()
    assert not Item.objects.exists() and not Submission.objects.exists()


# Leitura


def test_first_reading(owner, repository):
    items = {i.number: i for i in Item.objects.all()}
    assert set(items) == {7, 8, 9}
    assert (items[7].kind, items[9].kind) == ("issue", "pull")
    assert items[9].review and not items[9].mine and items[8].assigned
    assert services.priority(items[7]) == 0 and services.priority(items[8]) == 1
    assert items[9].url == f"https://github.com/{APP}/pull/9"
    checks = Check.objects.order_by("item")
    assert {(c.branch, c.result, c.item_id) for c in checks} == {
        ("main", "passou", None),
        ("dependencias", "passou", items[9].pk),
    }
    assert repository.synced_at and not repository.gaps


def test_next_readings_bring_only_changes(owner, repository, monkeypatch):
    calls, send = [], client.Client._send
    monkeypatch.setattr(
        client.Client, "_send", lambda self, m, t, b=None: calls.append(t) or send(self, m, t, b)
    )
    cycle(owner)
    assert calls == []  # ainda não venceu o intervalo
    number = simulated.add_issue("Mais uma")
    simulated.close(7)
    again(owner)
    assert any("state=all" in c and "since=" in c for c in calls)
    assert set(Item.objects.values_list("number", flat=True)) == {8, 9, number}
    again(owner)
    assert Item.objects.count() == 3  # repetir não duplica


def test_full_reading_drops_what_vanished(owner, repository):
    state = simulated.load()
    state["issues"]["501"] = [i for i in state["issues"]["501"] if i["number"] != 8]
    simulated.save(state)
    again(owner)
    assert Item.objects.filter(number=8).exists()  # a leitura parcial não tem como saber
    Repository.objects.update(full_at=timezone.now() - timedelta(days=2))
    again(owner)
    assert not Item.objects.filter(number=8).exists()


def test_many_issues_are_cut_and_declared(owner, repository, monkeypatch):
    monkeypatch.setattr(client, "PER_PAGE", 2)
    monkeypatch.setattr(sync, "MAX_PAGES", 1)
    Repository.objects.update(since=None)
    again(owner)
    repository.refresh_from_db()
    assert any("issues demais" in gap for gap in repository.gaps)


def test_missing_permission_is_a_gap_not_a_failure(owner, repository):
    simulated.change(denied=["/issues"])
    again(owner)
    assert set(Item.objects.values_list("number", flat=True)) == {9}
    simulated.change(denied=["/actions"])  # a permissão das issues voltou, a do Actions saiu
    again(owner)
    repository.refresh_from_db()
    assert repository.gaps == ["O token não permite ler os resultados do Actions."]
    assert not repository.error and not Check.objects.exists() and Item.objects.count() == 3


def test_lost_access_erases_the_copy(owner, repository):
    state = simulated.load()
    state["repositories"] = state["repositories"][1:]
    simulated.save(state)
    again(owner)
    repository.refresh_from_db()
    assert "não tem acesso" in repository.error
    assert not Item.objects.exists() and not Check.objects.exists()
    assert connection().state == State.CONNECTED


def test_name_taken_by_another_repository_is_not_read(owner, repository):
    state = simulated.load()
    state["repositories"][0]["id"] = 777
    state["issues"]["777"], state["runs"]["777"] = state["issues"]["501"], []
    simulated.save(state)
    item = submit(repository)
    again(owner)
    repository.refresh_from_db()
    item.refresh_from_db()
    assert "outro repositório" in repository.error and not Item.objects.exists()
    assert item.status == Status.FAILED and not posted()


def test_fork_branch_with_the_same_name_is_ignored(owner, repository):
    state = simulated.load()
    simulated._run(state, 501, "Testes", "failure")
    state["runs"]["501"][0]["head_repository_id"] = 999
    simulated.save(state)
    again(owner)
    assert not services.failing().exists()


@pytest.mark.parametrize(("fault", "failures"), [("fora", 1), ("incerto", 0), ("ritmo", 0)])
def test_failures_wait_and_recover(owner, repository, fault, failures):
    before = repository.synced_at
    Repository.objects.update(next_at=None)
    simulated.fail(fault)
    cycle(owner)
    assert connection().state == State.CONNECTED and connection().failures == failures
    assert (connection().retry_at is not None) == (fault != "incerto")
    assert Item.objects.count() == 3  # o que já se sabia continua, com a data da leitura
    repository.refresh_from_db()
    assert repository.synced_at == before
    again(owner)
    repository.refresh_from_db()
    assert repository.synced_at > before and not repository.error
    assert connection().failures == 0 and not connection().error


def test_strange_answers_do_not_break_the_cycle(owner, repository):
    state = simulated.load()
    state["issues"]["501"][0]["updated_at"] = "ontem"
    simulated.save(state)
    Repository.objects.update(since=None)
    again(owner)
    repository.refresh_from_db()
    assert "inválida" in repository.error and Item.objects.count() == 3


def test_general_stop_reads_and_sends_nothing(owner, repository, monkeypatch):
    item = submit(repository)
    gate.stop(owner.pk)
    monkeypatch.setattr(client.Client, "_send", lambda *args: pytest.fail("não devia chamar"))
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.CANCELLED and "parada geral" in item.error


def test_two_cycles_at_once(owner, repository, monkeypatch):
    cache.add(f"github:rodada:{owner.pk}", "1", 60)
    monkeypatch.setattr(client.Client, "_send", lambda *args: pytest.fail("não devia chamar"))
    again(owner)


def test_http_never_runs_inside_a_transaction(owner, repository, monkeypatch):
    """O teste já vive em uma transação: conta os níveis abertos a mais durante a chamada."""
    levels, send, base = set(), client.Client._send, len(database.savepoint_ids)

    def spy(self, *args):
        levels.add(len(database.savepoint_ids) - base)
        return send(self, *args)

    monkeypatch.setattr(client.Client, "_send", spy)
    submit(repository)
    again(owner)
    assert levels == {0}


# Desconexão


def test_disconnect_erases_token_copy_queue_and_derived_texts(signed_in, owner, repository):
    simulated.add_run("failure")
    again(owner)
    engine.collect(owner.pk)
    with data_scope(owner.pk):
        briefing.generate(owner.pk)
    activate_scope(owner.pk)
    assert BriefingItem.objects.filter(section=Section.PROJECT).exists()
    assert Notification.objects.filter(source="github-testes").exists()
    item = submit(repository)
    assert signed_in.send("delete", URL).json()["state"] == "revogado"
    activate_scope(owner.pk)
    assert connection().token == "" and connection().available == []
    assert not Repository.objects.exists() and not Item.objects.exists()
    assert not Check.objects.exists()
    assert not BriefingItem.objects.filter(section=Section.PROJECT).exists()
    assert not Signal.objects.filter(collector__startswith="github-").exists()
    assert not Notification.objects.filter(source__startswith="github-").exists()
    item.refresh_from_db()
    assert (item.status, item.body, item.repository) == (Status.CANCELLED, "", None)
    cycle(owner)
    assert not posted()


def test_disconnect_while_github_answers(owner, repository, monkeypatch):
    send = client.Client._send

    def slow(self, method, target, body=None):
        answer = send(self, method, target, body)
        if "/pulls" in target and connection().token:
            services.disconnect(connection(), None)
        return answer

    monkeypatch.setattr(client.Client, "_send", slow)
    again(owner)
    assert connection().state == State.REVOKED and not Item.objects.exists()


def test_removing_a_repository_keeps_the_others(signed_in, owner, repository):
    choose(signed_in, owner, 502, "pessoal")
    path = f"{URL}/repositories/{repository.pk}"
    data = signed_in.send("delete", path).json()
    assert [r["name"] for r in data["repositories"]] == [SITE]
    assert [r["name"] for r in data["available"]] == [APP]


# Escrita


def test_reading_only_repository_refuses_to_write(signed_in, owner):
    connect(signed_in, owner)
    repository = choose(signed_in, owner)
    arguments = {"repositorio": APP, "id": 501, "titulo": "Nova", "texto": ""}
    assert "desligada" in services.queue_issue(repository.context, arguments)
    assert not Submission.objects.exists()


def test_issue_and_comment_are_sent_once(owner, repository):
    issue, comment = submit(repository), submit(repository, "Revisado", number=9)
    again(owner)
    again(owner)
    issue.refresh_from_db()
    comment.refresh_from_db()
    assert issue.status == comment.status == Status.SENT
    assert issue.url.startswith(f"https://github.com/{APP}/issues/") and issue.body == ""
    assert len(posted()) == 2 and simulated.load()["writes"] == 2


def test_lost_confirmation_is_found_and_not_repeated(owner, repository):
    for number in (None, 9):
        item = submit(repository, number=number)
        simulated.fail("incerto", "POST")
        cycle(owner)
        item.refresh_from_db()
        assert item.status == Status.VERIFYING and item.body
        again(owner)
        item.refresh_from_db()
        assert item.status == Status.SENT and item.url
    assert simulated.load()["writes"] == 2


def test_unsent_issue_is_repeated_only_after_two_lookups(owner, repository):
    item = submit(repository)
    simulated.fail("perdido", "POST")
    cycle(owner)
    cycle(owner)  # antes do prazo, nem procura
    item.refresh_from_db()
    assert (item.status, item.lookups) == (Status.VERIFYING, 0)
    again(owner)
    item.refresh_from_db()
    assert (item.status, item.lookups) == (Status.VERIFYING, 1) and not posted()
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and item.attempts == 2 and len(posted()) == 1


def test_process_killed_while_sending(owner, repository):
    """O registro ficou em "enviando", e a issue já existe do outro lado."""
    item = submit(repository)
    before = timezone.now() - timedelta(minutes=5)
    simulated.add_issue("Nova", body=f"Texto\n\n{item.marker}")
    Submission.objects.update(status=Status.SENDING, sent_at=before, changed_at=before, attempts=1)
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and len(posted()) == 1


@pytest.mark.parametrize("fault", ["fora", "ritmo"])
def test_not_sent_goes_back_to_the_queue(owner, repository, fault):
    item = submit(repository)
    simulated.fail(fault, "POST")
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.QUEUED and item.retry_at > timezone.now()
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and len(posted()) == 1


def test_failed_reading_before_writing_is_not_uncertain(owner, repository):
    item = submit(repository)
    simulated.fail("incerto")
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.QUEUED and not posted()


def test_refused_write_warns_the_owner(owner, repository):
    item = submit(repository, number=9)
    simulated.change(denied=["/issues/9"])
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.FAILED
    assert Notification.objects.get(source="github-envios").title == "Envio ao GitHub: falhou"


def test_switching_write_off_cancels_the_queue(signed_in, owner, repository):
    item = submit(repository)
    path = f"{URL}/repositories/{repository.pk}"
    assert signed_in.send("patch", path, {"can_write": False}).status_code == 200
    activate_scope(owner.pk)
    item.refresh_from_db()
    assert item.status == Status.CANCELLED


def test_cancel_from_the_operation_center(signed_in, owner, repository):
    item = submit(repository)
    work = READERS["github"].read(READERS["github"].rows().get())
    assert work.can == ["cancelar"] and work.title == f"Nova issue em {APP}: Nova"
    path = f"/api/v1/operations/github/{item.pk}/cancelar"
    assert signed_in.send("post", path).status_code == 202
    cycle(owner)
    assert not posted()


# Aprovação e chat


def enable_chat(owner, slug="desenvolvimento", level=AutonomyLevel.COPILOT):
    AISettings.objects.update_or_create(owner=owner, defaults={"primary_model": FLUENT})
    Context.objects.filter(slug=slug).update(
        external_ai_allowed=True, autonomy_level=level, chat_tools=True
    )


def talk(browser, owner, queue, text, slug="desenvolvimento"):
    made = browser.send("post", f"/api/v1/contexts/{slug}/conversations", {"content": text})
    chat_tasks.generate_reply(*queue.pop())
    found = browser.get(f"/api/v1/conversations/{made.json()['id']}").json()["messages"][-1]
    activate_scope(owner.pk)
    return found


def test_chat_reads_the_copy_and_does_not_keep_the_titles(signed_in, owner, repository, queue):
    enable_chat(owner)
    enable_chat(owner, "pessoal")
    reply = talk(signed_in, owner, queue, 'use consultar_github {"busca":"frete"}')
    assert "Corrigir cálculo do frete" in reply["content"]
    assert reply["tools"][0]["result"] == "Itens em aberto enviados: 1."
    other = talk(signed_in, owner, queue, "use consultar_github {}", "pessoal")
    assert not other["tools"] or not other["tools"][0]["ok"]


def allow_code(browser, repository, allowed=True):
    path = f"{URL}/repositories/{repository.pk}"
    assert browser.send("patch", path, {"can_read_code": allowed}).status_code == 200


def change_code(**files):
    state = simulated.load()
    state["code"]["501"]["main"].update(files)
    simulated.save(state)


def ask_files(browser, owner, queue, *files, **more):
    order = json.dumps({"repositorio": APP, "arquivos": files, **more})
    return talk(browser, owner, queue, f"use ler_arquivos_github {order}")


def test_code_needs_its_own_permission(signed_in, owner, repository, queue):
    enable_chat(owner)
    assert not repository.can_read_code
    refused = ask_files(signed_in, owner, queue, "loja/frete.py")
    assert not refused["tools"] or not refused["tools"][0]["ok"]
    assert "total > 100" not in refused["content"]
    allow_code(signed_in, repository)
    assert "total > 100" in ask_files(signed_in, owner, queue, "loja/frete.py")["content"]
    allow_code(signed_in, repository, False)
    assert "total > 100" not in ask_files(signed_in, owner, queue, "loja/frete.py")["content"]


def test_permission_needs_recent_second_factor(signed_in, owner, repository, monkeypatch):
    from apps.core.api import RecentSecondFactor

    monkeypatch.setattr(RecentSecondFactor, "has_permission", lambda *args: False)
    path = f"{URL}/repositories/{repository.pk}"
    assert signed_in.send("patch", path, {"can_read_code": True}).status_code == 403


def test_chat_sees_the_project_without_secrets(signed_in, owner, repository, queue):
    enable_chat(owner)
    allow_code(signed_in, repository)
    order = json.dumps({"repositorio": APP})
    reply = talk(signed_in, owner, queue, f"use ver_projeto_github {order}")
    assert "- loja/frete.py" in reply["content"] and "Loja fictícia" in reply["content"]
    assert ".env" not in reply["content"] and "conter segredo: 1" in reply["content"]
    # O código e a lista não ficam guardados no registro da ferramenta.
    assert reply["tools"][0]["result"].startswith("Lista de ")
    folder = json.dumps({"repositorio": APP, "pasta": "loja/"})
    reply = talk(signed_in, owner, queue, f"use ver_projeto_github {folder}")
    assert "- loja/pedido.py" in reply["content"] and "test_frete" not in reply["content"]


def test_chat_never_opens_secrets_nor_invented_paths(signed_in, owner, repository, queue):
    enable_chat(owner)
    allow_code(signed_in, repository)
    change_code(**{"config.py": 'CHAVE = "AIza' + "a" * 35 + '"', "node_modules/x.js": "oculto()"})
    files = [".env", "config.py", "node_modules/x.js", "../fora.py", "nada.py", "README.md"]
    reply = ask_files(signed_in, owner, queue, *files)
    assert "Loja fictícia" in reply["content"]
    for secret in ("ficticia\n", "AIzaa", "oculto()"):
        assert secret not in reply["content"]
    assert reply["tools"][0]["result"].startswith("Arquivos enviados: 1 de 6")


def test_chat_never_receives_a_written_password(signed_in, owner, repository, queue):
    enable_chat(owner)
    allow_code(signed_in, repository)
    code = 'SECRET_KEY = config("SECRET_KEY", default="valor-ficticio")\nDEBUG = True\n'
    change_code(**{"ajustes.py": code, "README.md": "# Loja\n\nSENHA=valor-ficticio\n"})
    reply = ask_files(signed_in, owner, queue, "ajustes.py", "README.md")
    assert "DEBUG = True" in reply["content"] and "OCULTO_" in reply["content"]
    order = json.dumps({"repositorio": APP})
    tree = talk(signed_in, owner, queue, f"use ver_projeto_github {order}")
    assert "SENHA=OCULTO_" in tree["content"]
    assert "valor-ficticio" not in reply["content"] + tree["content"]


def test_long_file_is_cut_and_continues(signed_in, owner, repository, queue):
    enable_chat(owner)
    allow_code(signed_in, repository)
    change_code(**{"longo.py": "\n".join(f"linha_{n} = {n}" for n in range(1, 4001))})
    activate_scope(owner.pk)
    order = tools_of_chat.CodeFiles(repositorio=APP, arquivos=["longo.py", "README.md"])
    first = read_directly(repository, order)
    assert len(first.text) <= tools_of_chat.MAX_CODE and "Loja fictícia" in first.text
    following = int(first.text.split("linha_inicial ")[1].split(")")[0])
    assert f"linha_{following - 1} = " in first.text and f"linha_{following} = " not in first.text
    order = tools_of_chat.CodeFiles(repositorio=APP, arquivos=["longo.py"], linha_inicial=following)
    assert f"linha_{following} = " in read_directly(repository, order).text


def read_directly(repository, order):
    reply = Message(owner=repository.owner, context=repository.context)
    return tools_of_chat._project_files(reply, order)


def test_big_project_is_summed_up_by_folder():
    paths = [f"app/modulo{n}/parte{m}.py" for n in range(40) for m in range(40)] + ["README.md"]
    text = tools_of_chat._outline(paths, 2000)
    assert "- app/modulo7/ (arquivos: 40)" in text and "- README.md" in text
    assert len(text) <= 2000


def test_code_of_another_context_is_out_of_reach(signed_in, owner, repository, queue):
    allow_code(signed_in, repository)
    enable_chat(owner, "pessoal")
    order = json.dumps({"repositorio": APP, "arquivos": ["loja/frete.py"]})
    reply = talk(signed_in, owner, queue, f"use ler_arquivos_github {order}", "pessoal")
    assert "total > 100" not in reply["content"]


def test_token_without_contents_is_explained(signed_in, owner, repository, queue):
    enable_chat(owner)
    allow_code(signed_in, repository)
    simulated.change(denied=["/git/"])
    reply = ask_files(signed_in, owner, queue, "README.md")
    assert not reply["tools"][0]["ok"] and "Contents" in reply["tools"][0]["result"]


def test_code_is_read_outside_a_transaction(signed_in, owner, repository, queue, monkeypatch):
    enable_chat(owner)
    allow_code(signed_in, repository)
    levels, answer = [], simulated.answer
    before = len(database.savepoint_ids)

    def spy(*args):
        levels.append(len(database.savepoint_ids))
        return answer(*args)

    monkeypatch.setattr(simulated, "answer", spy)
    assert ask_files(signed_in, owner, queue, "README.md")["tools"][0]["ok"]
    assert levels and set(levels) == {before}


def guidance(owner, slug):
    activate_scope(owner.pk)
    context = Context.objects.get(slug=slug)
    return tools_of_chat.guidance(Message(owner=owner, context=context))


def test_chat_knows_what_is_switched_off(signed_in, owner):
    assert "Ferramentas no chat" in guidance(owner, "desenvolvimento")
    enable_chat(owner)
    enable_chat(owner, "pessoal")
    assert "não está conectado" in guidance(owner, "desenvolvimento")
    connect(signed_in, owner)
    assert "nenhum repositório" in guidance(owner, "desenvolvimento")
    found = choose(signed_in, owner)
    assert APP in guidance(owner, "desenvolvimento")
    assert APP not in guidance(owner, "pessoal")  # um contexto não sabe do outro
    allow_code(signed_in, found)
    assert guidance(owner, "desenvolvimento") == ""


def test_guidance_reaches_the_model(signed_in, owner, queue, monkeypatch):
    seen = []
    real = chat_tasks.stream_reply
    monkeypatch.setattr(
        chat_tasks, "stream_reply", lambda **k: seen.append(str(k["messages"])) or real(**k)
    )
    talk(signed_in, owner, queue, "Consegue analisar meus projetos?", "pessoal")
    assert "Contextos, Pessoal, na opção Ferramentas no chat" in seen[0]


def test_chat_proposal_always_waits(signed_in, owner, repository, queue, approved):
    enable_chat(owner, level=AutonomyLevel.EXECUTOR)
    ToolAuthorization.objects.create(
        owner=owner, context=repository.context, tool=services.CREATE_ISSUE
    )
    assert not gate.runs_alone(repository.context, services.CREATE_ISSUE)
    order = {"repositorio": APP, "titulo": "Ajustar", "texto": "Detalhe"}
    talk(signed_in, owner, queue, f"use propor_issue {json.dumps(order)}")
    request = ActionRequest.objects.get()
    assert request.status == ActionStatus.PENDING and not approved
    assert request.preview == ["Repositório privado", "Ajustar", "Detalhe"]
    cycle(owner)
    assert not posted()
    gate.approve(request, request.fingerprint)
    execute_action(*approved.pop())
    cycle(owner)
    assert [i["title"] for i in posted()] == ["Ajustar"]
    assert "Na fila de envio" in ActionRequest.objects.get().result


def test_public_repository_is_announced_in_the_request(signed_in, owner, queue, approved):
    connect(signed_in, owner)
    choose(signed_in, owner, 502, write=True)
    enable_chat(owner)
    order = {"repositorio": SITE, "numero": 3, "texto": "Pronto"}
    talk(signed_in, owner, queue, f"use propor_comentario {json.dumps(order)}")
    assert "PÚBLICO" in ActionRequest.objects.get().preview[0]


def test_standing_authorization_is_refused(signed_in, owner):
    signed_in.confirm_code()
    body = {"context": "desenvolvimento", "tool": services.COMMENT, "allowed": True}
    assert signed_in.send("put", "/api/v1/authorizations", body).status_code == 400
    assert all(tools.get(key).always_asks for key in (services.COMMENT, services.CREATE_ISSUE))


def test_repository_gone_between_approval_and_execution(owner, repository):
    context = repository.context
    arguments = {"repositorio": APP, "id": 501, "titulo": "Nova", "texto": ""}
    services.remove(repository, None)
    assert services.queue_issue(context, arguments).startswith("Nada foi enviado.")


# Monitoramento, resumo e automações


def test_monitoring_warns_once_and_resolves(owner, repository):
    simulated.add_run("failure")
    again(owner)
    for _ in range(2):
        engine.collect(owner.pk)
        activate_scope(owner.pk)
    notices = Notification.objects.filter(source="github-testes")
    assert [n.title for n in notices] == [f"Testes falharam em {APP}"]
    assert Notification.objects.filter(source="github-revisoes").count() == 1
    simulated.add_run("success")
    again(owner)
    engine.collect(owner.pk)
    activate_scope(owner.pk)
    assert Signal.objects.get(collector="github-testes").resolved_at


def test_idle_pulls(signed_in, owner):
    connect(signed_in, owner)
    choose(signed_in, owner, 502)
    engine.collect(owner.pk)
    activate_scope(owner.pk)
    assert Signal.objects.get(collector="github-parados").items[0].endswith("#3")


def test_briefing_has_projects_and_declares_old_data(owner, repository):
    simulated.add_run("failure")
    again(owner)
    found = briefing.generate(owner.pk)
    titles = [i.title for i in found.items.filter(section=Section.PROJECT)]
    assert titles == [
        "Testes falhou em main",
        "#9 Atualizar dependências",
        "#8 Melhorar a tela de busca",
    ]
    Repository.objects.update(synced_at=timezone.now() - timedelta(hours=2))
    source = next(s for s in briefing.generate(owner.pk).sources if s["key"] == "github")
    assert source["state"] == "desatualizada" and APP not in source["detail"]


def test_briefing_without_github_does_not_mention_it(owner):
    assert "github" not in [s["key"] for s in briefing.generate(owner.pk).sources]


def test_report_by_priority(owner, repository):
    with data_scope(owner.pk, repository.context_id):
        high, normal, low, *_ = reports.projects()
    assert high["items"] == [f"{APP} #7 Corrigir cálculo do frete"]
    assert len(normal["items"]) == 1 and low["items"] == []


@pytest.mark.parametrize(
    ("labels", "expected"),
    [(["P0"], 0), (["prioridade: alta"], 0), (["highlight"], 1), (["low"], 2), ([], 1)],
)
def test_priority_comes_from_the_labels(labels, expected):
    assert services.priority(Item(labels=labels)) == expected


def test_old_submissions_are_pruned(owner, repository):
    item = submit(repository)
    again(owner)
    Submission.objects.update(created_at=timezone.now() - timedelta(days=40))
    cycle(owner)
    assert not Submission.objects.filter(pk=item.pk).exists()


# Protocolo, com um servidor local que fala como a API


class FakeGithub(BaseHTTPRequestHandler):
    status, headers_out, answer = 200, {}, {}
    seen: list = []

    def _reply(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.seen.append((self.command, self.path, dict(self.headers), body))
        status, headers, answer = self.status, self.headers_out, self.answer
        if self.path.startswith("/repos/velho"):
            status, answer = 301, {}
            headers = {"Location": f"http://{self.headers['Host']}/repositories/1"}
        elif self.path == "/repos/fora":
            status, answer, headers = 301, {}, {"Location": "http://outro.example/x"}
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(answer if isinstance(answer, bytes) else json.dumps(answer).encode())

    do_GET = do_POST = _reply

    def log_message(self, *args):
        pass


@pytest.fixture
def server(settings):
    settings.AI_SIMULATED = False
    FakeGithub.status, FakeGithub.headers_out, FakeGithub.answer = 200, {}, {}
    FakeGithub.seen = []
    found = HTTPServer(("127.0.0.1", 0), FakeGithub)
    threading.Thread(target=found.serve_forever, daemon=True).start()
    settings.GITHUB_URL = f"http://127.0.0.1:{found.server_port}"
    yield FakeGithub
    found.shutdown()
    found.server_close()


def test_protocol(server):
    server.answer = {"id": 1}
    api = client.Client(TOKEN)
    assert api.get("/user") == {"id": 1}
    api.post("/repos/a/b/issues", {"title": "É"})
    (_, _, headers, _), (method, path, _, body) = server.seen
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert headers["X-Github-Api-Version".replace("Github", "GitHub")] == client.VERSION
    assert headers["User-Agent"] == "dephus" and "json" in headers["Accept"]
    assert (method, path, json.loads(body)) == ("POST", "/repos/a/b/issues", {"title": "É"})


def test_pages_stop_at_the_end_and_at_the_limit(server, monkeypatch):
    monkeypatch.setattr(client, "PER_PAGE", 2)
    server.answer = [1, 2]
    assert client.Client(TOKEN).pages("/x", 3) == ([1, 2] * 3, True)
    server.answer = [1]
    assert client.Client(TOKEN).pages("/x", 3) == ([1], False)


def test_redirect_only_inside_the_api(server):
    server.answer = {"id": 1}
    assert client.Client(TOKEN).get("/repos/velho") == {"id": 1}
    with pytest.raises(client.Failure) as caught:
        client.Client(TOKEN).get("/repos/fora")
    assert caught.value.kind == "negado"


@pytest.mark.parametrize(
    ("status", "headers", "answer", "kind", "wait"),
    [
        (401, {}, {"message": "Bad credentials"}, "chave", 0),
        (403, {}, {"message": "Resource not accessible"}, "negado", 0),
        (404, {}, {"message": "Not Found"}, "negado", 0),
        (403, {"Retry-After": "17"}, {}, "ritmo", 17),
        (403, {}, {"message": "You have exceeded a secondary rate limit"}, "ritmo", 60),
        (429, {}, {}, "ritmo", 60),
        (429, {"Retry-After": "999999"}, {}, "ritmo", client.MAX_WAIT),
        (422, {}, {"message": TOKEN}, "recusado", 0),
        (410, {}, {}, "recusado", 0),
        (503, {}, {}, "incerto", 0),
        (200, {}, b"<html>", "incerto", 0),
    ],
)
def test_protocol_errors(server, status, headers, answer, kind, wait):
    server.status, server.headers_out, server.answer = status, headers, answer
    with pytest.raises(client.Failure) as caught:
        client.Client(TOKEN).post("/x", {})
    assert (caught.value.kind, caught.value.wait) == (kind, wait)
    assert TOKEN not in str(caught.value)


def test_primary_limit_waits_for_the_reset(server):
    reset = int(time.time()) + 120
    server.status = 403
    server.headers_out = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset)}
    with pytest.raises(client.Failure) as caught:
        client.Client(TOKEN).get("/user")
    assert caught.value.kind == "ritmo" and 100 < caught.value.wait <= 121


def test_no_connection_means_nothing_was_sent(settings):
    settings.AI_SIMULATED, settings.GITHUB_URL = False, "http://127.0.0.1:1"
    with pytest.raises(client.Failure) as caught:
        client.Client(TOKEN).get("/user")
    assert caught.value.kind == "fora"


def test_real_token_never_leaves_in_simulated_mode(server, settings):
    settings.AI_SIMULATED = True
    client.Client(TOKEN).get("/user")
    assert server.seen == []


def test_screen_keeps_reading_until_the_repository_is_read(signed_in, owner, repository):
    """A lista de repositórios termina antes: só ela não basta para a tela parar de reler."""
    rows = signed_in.get(URL).json()["repositories"]
    assert [row["reading"] for row in rows] == [False]
    assert signed_in.send("post", f"{URL}/refresh").status_code == 200
    activate_scope(owner.pk)
    Connection.objects.update(listed_at=timezone.now())
    assert signed_in.get(URL).json()["repositories"][0]["reading"] is True
    cycle(owner)
    assert signed_in.get(URL).json()["repositories"][0]["reading"] is False
