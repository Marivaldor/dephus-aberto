import json
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.core.cache import cache
from django.db import connection as database
from django.utils import timezone

from apps.audit.models import AuditEvent
from apps.chat.models import FileUse
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import activate_scope, data_scope
from apps.heartbeat import engine
from apps.heartbeat.models import Signal
from apps.knowledge import services as knowledge
from apps.knowledge import tasks as knowledge_tasks
from apps.knowledge.models import Chunk, Document
from apps.notifications.models import Notification, NotificationSettings
from apps.notion import client, content, outbox, services, simulated, sync, tasks
from apps.notion.models import Connection, Page, Source, State, Status, Submission
from apps.operations.readers import READERS
from apps.policy import gate
from apps.policy.models import ActionRequest, ToolAuthorization
from apps.policy.models import Status as ActionStatus
from tests.test_github import approved, enable_chat  # noqa: F401
from tests.test_knowledge import ask, drain, found, queue, service  # noqa: F401

URL = "/api/v1/notion"
HOME, TASKS, OTHER = simulated.HOME, simulated.TASKS, simulated.OTHER
WORK = "profissional"


@pytest.fixture(autouse=True)
def fast(monkeypatch, settings, owner):
    settings.AI_SIMULATED = True
    monkeypatch.setattr(tasks.run, "delay", lambda *args: None)
    activate_scope(owner.pk)
    NotificationSettings.objects.create(
        owner=owner, quiet_start="00:00", quiet_end="00:00", daily_limit=100
    )


def cycle(owner):
    sync.run(owner.pk)
    activate_scope(owner.pk)


def again(owner):
    """Antecipa tudo o que estava marcado para depois."""
    Page.objects.exclude(next_at=None).update(next_at=timezone.now())
    Connection.objects.update(retry_at=None)
    Submission.objects.update(retry_at=None)
    cycle(owner)


def connection():
    return Connection.objects.get()


def connect(browser, owner, token=simulated.TOKEN):
    browser.confirm_code()
    answer = browser.send("put", URL, {"token": token})
    assert answer.status_code == 200, answer.content
    cycle(owner)


def choose(browser, owner, key=HOME, context="pessoal", write=False):
    body = {"link": simulated.link(key), "context": context}
    answer = browser.send("post", f"{URL}/sources", body)
    assert answer.status_code == 200, answer.content
    cycle(owner)
    source = Page.objects.get(external_id=key).source
    if write:
        path = f"{URL}/sources/{source.pk}"
        assert browser.send("patch", path, {"can_write": True}).status_code == 200
        activate_scope(owner.pk)
        source.refresh_from_db()
    return source


@pytest.fixture
def source(signed_in, owner):
    connect(signed_in, owner)
    return choose(signed_in, owner, write=True)


def titles():
    return sorted(Page.objects.values_list("title", flat=True))


def text(title):
    document = Document.objects.get(name=title)
    return bytes(document.file.content).decode()


def submit(source, title="Lista de compras", body="- Tinta\n- Pincel"):
    arguments = {"destino": str(source.pk), "titulo": title, "texto": body}
    answer = services.queue_page(source.context, arguments)
    assert answer.startswith("Na fila"), answer
    return Submission.objects.latest("created_at")


def posted() -> list:
    """O que existe de fato do outro lado."""
    return [n for n in simulated.load()["nodes"].values() if "Referência: dephus-" in n["body"]]


# Conexão


@pytest.mark.parametrize("wrong", ["", "abc", "ntn_curto", "Bearer " + simulated.TOKEN])
def test_wrong_tokens_are_refused(signed_in, wrong):
    signed_in.confirm_code()
    assert signed_in.send("put", URL, {"token": wrong}).status_code == 400
    assert not Connection.objects.exists()


def test_changes_need_a_recent_second_factor(signed_in, settings):
    settings.RECENT_SECOND_FACTOR_SECONDS = 0
    assert signed_in.send("put", URL, {"token": simulated.TOKEN}).status_code == 403


def test_connection_is_checked_and_the_token_never_shows(signed_in, owner):
    connect(signed_in, owner)
    answer = signed_in.get(URL)
    assert (answer.json()["state"], answer.json()["workspace"]) == ("conectado", "Espaço fictício")
    assert "ficticio" not in connection().token and simulated.TOKEN not in answer.content.decode()
    events = AuditEvent.objects.filter(action__startswith="notion.")
    assert {e.action for e in events} == {"notion.token_gravado", "notion.conectado"}
    assert "ntn_" not in str([e.details for e in events])


def test_personal_token_is_not_accepted(signed_in, owner):
    """Ele alcançaria tudo o que a conta do dono alcança."""
    connect(signed_in, owner, simulated.PERSONAL)
    assert connection().state == State.BLOCKED and "conexão interna" in connection().error


def test_refused_token_suspends_and_keeps_everything(signed_in, owner, source, monkeypatch):
    item = submit(source)
    simulated.fail("chave", "ESCRITA")
    again(owner)
    item.refresh_from_db()
    assert connection().state == State.BLOCKED and item.status == Status.QUEUED
    assert "Casa" in titles()
    with monkeypatch.context() as patch:
        patch.setattr(client, "exchange", lambda *args: pytest.fail("não devia chamar"))
        again(owner)
    signed_in.confirm_code()
    assert signed_in.send("post", f"{URL}/retry").status_code == 200
    activate_scope(owner.pk)
    again(owner)
    assert connection().state == State.CONNECTED and len(posted()) == 1


# Páginas de entrada


@pytest.mark.parametrize(
    ("link", "good"),
    [
        (f"https://www.notion.so/Titulo-caf-{HOME}?pvs=4", True),
        (f"https://app.notion.com/p/espaco/{HOME}#ancora", True),
        (f"https://espaco.notion.site/Base-{TASKS}?v={OTHER}", True),
        (HOME, True),
        ("00000000-0000-0000-0000-000000000001", True),
        (f"https://notion.so.exemplo.com/{HOME}", False),
        ("https://www.notion.so/", False),
        ("https://[", False),
        ("qualquer coisa", False),
    ],
)
def test_links(link, good):
    if good:
        assert services.parse_link(link) == (TASKS if TASKS in link else HOME)
    else:
        with pytest.raises(services.Refused):
            services.parse_link(link)


def test_side_view_opens_the_page_and_not_the_base():
    assert services.parse_link(f"https://www.notion.so/{TASKS}?v={OTHER}&p={HOME}") == HOME


def test_first_reading(signed_in, owner, source):
    assert source.name == "Casa" and source.synced_at
    assert titles() == [
        "Casa",
        "Pintar o portão",
        "Reforma da cozinha",
        "Tarefas da casa",
        "Trocar o filtro",
    ]
    kitchen = text("Reforma da cozinha")
    assert kitchen.startswith("# Reforma da cozinha") and "4.200 reais" in kitchen
    assert "assinatura=segredo" not in kitchen  # o endereço assinado abriria a foto
    assert "Situação: A fazer" in text("Trocar o filtro")
    assert "<page" not in text("Casa") and "Reforma da cozinha" in text("Casa")
    [shown] = signed_in.get(URL).json()["sources"]
    assert (shown["name"], shown["pages"], shown["gaps"]) == ("Casa", 4, [])


def test_a_base_can_be_the_entrance(signed_in, owner):
    connect(signed_in, owner)
    base = choose(signed_in, owner, TASKS, write=True)
    assert titles() == ["Pintar o portão", "Tarefas da casa", "Trocar o filtro"]
    submit(base, "Regar a horta")
    again(owner)
    assert "Regar a horta" in titles() and Submission.objects.get().status == Status.SENT


def test_page_belongs_to_a_single_context(signed_in, owner, source):
    for link in (HOME, TASKS):  # a própria e uma de dentro
        body = {"link": link, "context": "desenvolvimento"}
        answer = signed_in.send("post", f"{URL}/sources", body)
        assert answer.status_code == 400 and "dentro de Casa" in answer.json()["detail"]


def test_page_chosen_apart_stays_in_its_own_context(signed_in, owner):
    connect(signed_in, owner)
    choose(signed_in, owner, TASKS, "desenvolvimento")
    choose(signed_in, owner, HOME)
    slugs = {p.title: p.context.slug for p in Page.objects.all()}
    assert slugs["Tarefas da casa"] == slugs["Trocar o filtro"] == "desenvolvimento"
    assert slugs["Reforma da cozinha"] == "pessoal"


def test_context_without_formal_authorization_is_closed(signed_in, owner):
    connect(signed_in, owner)
    body = {"link": HOME, "context": WORK}
    assert signed_in.send("post", f"{URL}/sources", body).status_code == 400


def test_lost_authorization_stops_reading_showing_and_writing(
    signed_in,
    owner,
    source,
    queue,  # noqa: F811
    monkeypatch,
):
    drain(queue)
    item = submit(source)
    Context.objects.filter(slug="pessoal").update(requires_authorization=True)
    assert found(signed_in, "marceneiro")["items"] == []
    activate_scope(owner.pk)
    monkeypatch.setattr(client, "exchange", lambda *args: pytest.fail("não devia chamar"))
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.CANCELLED
    assert signed_in.get(URL).json()["sources"][0]["pages"] == 0


def test_other_user_sees_nothing(owner, other_user, source):
    submit(source)
    activate_scope(other_user.pk)
    for model in (Connection, Source, Page, Submission, Document):
        assert not model.objects.exists()


# Mudanças


def test_only_changed_pages_have_the_text_read_again(owner, source, monkeypatch):
    real, seen = client.exchange, []

    def spy(method, url, *args):
        seen.append(url)
        return real(method, url, *args)

    monkeypatch.setattr(client, "exchange", spy)
    again(owner)
    assert seen and not any("/markdown" in url for url in seen)
    simulated.change(simulated.find("Reforma da cozinha"), body="O marceneiro desistiu.")
    simulated.change(simulated.find("Pintar o portão"), body="De azul.")
    seen.clear()
    again(owner)
    assert sum("/markdown" in url for url in seen) == 2
    assert "desistiu" in text("Reforma da cozinha") and "De azul" in text("Pintar o portão")


def test_second_change_in_the_same_minute_is_not_lost(owner, source):
    key = simulated.find("Reforma da cozinha")
    simulated.change(key, body="primeira")
    again(owner)
    simulated.change(key, body="segunda")
    again(owner)
    assert "segunda" in text("Reforma da cozinha")


def test_new_deleted_and_nested_pages(owner, source):
    inner = simulated.add("Medidas", "Bancada de 2,10 m", simulated.find("Reforma da cozinha"))
    simulated.nest(inner)  # dentro de uma coluna, por exemplo
    again(owner)
    assert "2,10" in text("Medidas")
    simulated.trash(simulated.find("Trocar o filtro"))
    again(owner)
    assert "Trocar o filtro" not in titles()
    simulated.trash(simulated.find("Reforma da cozinha"))
    again(owner)
    assert not {"Medidas", "Reforma da cozinha"} & set(titles())
    assert not Document.objects.filter(name__in=["Medidas", "Reforma da cozinha"]).exists()


def test_text_that_imitates_a_child_page_brings_nothing(owner, source):
    """`Projeto Horta` é visível para a conexão, mas não está dentro da página escolhida."""
    fake = f'<page url="{simulated.link(OTHER)}">Horta</page>'
    simulated.change(HOME, body=f"Veja {fake}\n\n```\n{fake}\n```")
    again(owner)
    assert "Projeto Horta" not in titles() and "gotejamento" not in str(
        [bytes(d.file.content) for d in Document.objects.all()]
    )


def test_quoted_page_stays_where_it_is(owner, source):
    """Outra página da mesma árvore imita a marca: a verdadeira não sai do lugar nem some."""
    inner = simulated.add("Medidas", "2,10", simulated.find("Reforma da cozinha"))
    again(owner)
    simulated.change(HOME, body=f'<page url="{simulated.link(inner)}">Medidas</page>')
    again(owner)
    again(owner)
    assert Page.objects.get(external_id=inner).parent.title == "Reforma da cozinha"
    assert "2,10" in text("Medidas")


def test_page_moved_between_sources_changes_context(signed_in, owner, source):
    garden = choose(signed_in, owner, OTHER, "desenvolvimento")
    key = simulated.find("Reforma da cozinha")
    simulated.change(key, parent=OTHER)
    simulated.change(OTHER)
    simulated.change(HOME)
    again(owner)
    again(owner)
    page = Page.objects.get(external_id=key)
    assert page.source == garden and page.document.context.slug == "desenvolvimento"


def test_row_moved_out_of_a_base_is_not_lost(owner, source):
    row, kitchen = simulated.find("Trocar o filtro"), simulated.find("Reforma da cozinha")
    simulated.change(row, parent=kitchen)
    simulated.change(kitchen)
    for _ in range(3):
        again(owner)
    page = Page.objects.get(external_id=row)
    assert page.parent.external_id == kitchen and not page.listed


def test_page_moved_inside_the_same_source(owner, source):
    inner = simulated.add("Medidas", "2,10", HOME)
    again(owner)
    kitchen = simulated.find("Reforma da cozinha")
    simulated.change(inner, parent=kitchen)
    simulated.change(HOME)
    simulated.change(kitchen)
    again(owner)
    again(owner)
    assert Page.objects.get(external_id=inner).parent.external_id == kitchen


def test_lost_access_erases_the_copy(owner, source):
    simulated.share(simulated.find("Reforma da cozinha"), False)
    again(owner)
    assert "Reforma da cozinha" not in titles()
    simulated.share(HOME, False)
    again(owner)
    source.refresh_from_db()
    assert not Document.objects.exists() and "liberada" in source.error
    assert connection().state == State.CONNECTED
    simulated.share(HOME, True)
    again(owner)
    source.refresh_from_db()
    assert source.error == "" and "Trocar o filtro" in titles()


def test_limit_of_pages_is_declared(owner, source, monkeypatch):
    monkeypatch.setattr(sync, "MAX_PAGES", 6)
    for number in range(4):
        simulated.add(f"Extra {number}", "x")
    again(owner)
    assert Page.objects.count() == 6
    assert Page.objects.get(external_id=HOME).gap == sync.FULL


def test_long_base_is_read_in_parts(owner, source, monkeypatch):
    monkeypatch.setattr(client, "PER_PAGE", 1)
    again(owner)
    assert {"Pintar o portão", "Trocar o filtro"} <= set(titles())
    monkeypatch.setattr(sync, "ROW_PAGES", 1)
    again(owner)
    assert Page.objects.get(external_id=TASKS).gap == sync.FULL


def test_space_limit_is_declared(owner, source, settings):
    settings.FILES_LIMIT = 10
    simulated.change(HOME, body="x" * 500)
    again(owner)
    page = Page.objects.get(external_id=HOME)
    assert page.document is None and "espaço" in page.gap


@pytest.mark.parametrize(("fault", "failures"), [("fora", 1), ("ritmo", 0)])
def test_failures_wait_and_recover(owner, source, fault, failures):
    simulated.fail(fault)
    again(owner)
    assert connection().failures == failures and connection().retry_at > timezone.now()
    again(owner)
    assert (connection().failures, connection().error) == (0, "")


@pytest.mark.parametrize(
    "broken", [{}, {"last_edited_time": "ontem", "parent": None}, {"properties": [1]}]
)
def test_strange_answers_do_not_break_the_cycle(owner, source, monkeypatch, broken):
    monkeypatch.setattr(client, "exchange", lambda *args: (200, {}, broken))
    again(owner)
    source.refresh_from_db()
    assert connection().state == State.CONNECTED and source.error


def test_general_stop_reads_and_sends_nothing(owner, source, monkeypatch):
    item = submit(source)
    gate.stop(owner.pk)
    monkeypatch.setattr(client, "exchange", lambda *args: pytest.fail("não devia chamar"))
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.CANCELLED


def test_two_cycles_at_once(owner, source, monkeypatch):
    cache.add(f"notion:rodada:{owner.pk}", "1", 60)
    monkeypatch.setattr(client, "exchange", lambda *args: pytest.fail("não devia chamar"))
    again(owner)


def test_http_never_runs_inside_a_transaction(owner, source, monkeypatch):
    """O teste já vive em uma transação: conta os níveis abertos a mais durante a chamada."""
    levels, real, base = set(), client.exchange, len(database.savepoint_ids)

    def spy(*args):
        levels.add(len(database.savepoint_ids) - base)
        return real(*args)

    monkeypatch.setattr(client, "exchange", spy)
    submit(source)
    again(owner)
    assert levels == {0}


# Busca, chat e avisos


def test_search_finds_pages_and_the_files_list_stays_clean(signed_in, source, queue):  # noqa: F811
    drain(queue)
    [first, *_] = found(signed_in, "marceneiro")["items"]
    assert first["name"] == "Reforma da cozinha"
    path = f"/api/v1/documents/{first['document']}"
    document = signed_in.get(path).json()
    assert document["origin"] == "notion" and document["url"].startswith("https://www.notion.so/")
    assert signed_in.send("delete", path).status_code == 400
    listed = signed_in.get("/api/v1/contexts/pessoal/documents").json()
    assert listed["items"] == [] and listed["copies"] == 4


def test_chat_uses_pages_only_when_allowed(signed_in, owner, source, queue):  # noqa: F811
    drain(queue)
    enable_chat(owner, "pessoal")
    reply = ask(signed_in, queue, "Quanto cobrou o marceneiro?")
    assert reply["files"], reply
    path = f"{URL}/sources/{source.pk}"
    signed_in.confirm_code()
    assert signed_in.send("patch", path, {"use_in_chat": False}).status_code == 200
    assert not ask(signed_in, queue, "Quanto cobrou o marceneiro?")["files"]


def test_changed_text_replaces_chunks_and_citations(
    signed_in,
    owner,
    source,
    queue,  # noqa: F811
):
    drain(queue)
    enable_chat(owner, "pessoal")
    ask(signed_in, queue, "Quanto cobrou o marceneiro?")
    activate_scope(owner.pk)
    used = FileUse.objects.filter(chunk__document__name="Reforma da cozinha")
    assert used.exists()
    simulated.change(simulated.find("Reforma da cozinha"), body="Suspensa.")
    again(owner)
    assert not used.exists()
    assert not Chunk.objects.filter(text__contains="marceneiro").exists()
    drain(queue)
    activate_scope(owner.pk)
    assert Chunk.objects.filter(text__contains="Suspensa").exists()


def test_old_reading_never_overwrites_the_new_text(owner, source, queue, monkeypatch):  # noqa: F811
    drain(queue)
    activate_scope(owner.pk)
    page = Page.objects.get(title="Reforma da cozinha")
    fields = {"origin": "notion", "name": "x", "url": "", "use_in_chat": True}

    def store(words):
        activate_scope(owner.pk)
        document = Document.objects.get(pk=page.document_id)
        knowledge.store_copy(page.context, document, page.external_id, words, **fields)

    store("versão um")
    real = knowledge_tasks.reader.extract

    def slow(*args):
        monkeypatch.setattr(knowledge_tasks.reader, "extract", real)
        result = real(*args)
        store("versão dois")
        knowledge_tasks.read_document(str(owner.pk), str(page.document_id))
        return result

    monkeypatch.setattr(knowledge_tasks.reader, "extract", slow)
    knowledge_tasks.read_document(str(owner.pk), str(page.document_id))
    activate_scope(owner.pk)
    assert [c.text for c in Chunk.objects.filter(document=page.document_id)] == ["versão dois"]


def test_monitoring_tells_about_the_connection(owner, source):
    simulated.fail("chave")
    again(owner)
    engine.collect(owner.pk)
    activate_scope(owner.pk)
    assert Signal.objects.get(collector="notion-conexao").title == "Notion suspenso"


# Escrita


def test_reading_is_the_default(signed_in, owner):
    connect(signed_in, owner)
    source = choose(signed_in, owner)
    arguments = {"destino": str(source.pk), "titulo": "x", "texto": ""}
    assert services.queue_page(source.context, arguments).startswith("Nada foi enviado")
    assert not Submission.objects.exists()


def test_page_is_created_once_and_appears_in_the_copy(owner, source):
    item = submit(source)
    cycle(owner)
    item.refresh_from_db()
    assert (item.status, item.body) == (Status.SENT, "") and item.url
    cycle(owner)
    assert len(posted()) == 1 and "Lista de compras" in titles()


def test_what_is_sent_mentions_nobody_and_fetches_nothing(owner, source):
    body = 'Oi <mention url="x">Ana</mention>\n\n![foto](https://fora.exemplo/?dado=1)\n\n`<b>`'
    submit(source, body=body)
    cycle(owner)
    sent = posted()[0]["body"]
    assert '\\<mention url="x">' in sent and "![" not in sent and "`<b>`" in sent


@pytest.mark.parametrize("entrance", [HOME, TASKS])
def test_lost_confirmation_is_found_and_not_repeated(signed_in, owner, entrance):
    connect(signed_in, owner)
    item = submit(choose(signed_in, owner, entrance, write=True))
    simulated.fail("incerto", "ESCRITA")
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.VERIFYING
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and item.url and len(posted()) == 1


def test_unsent_page_is_repeated_only_after_two_searches(owner, source):
    item = submit(source)
    simulated.fail("perdido", "ESCRITA")
    cycle(owner)
    again(owner)
    item.refresh_from_db()
    assert (item.status, item.lookups) == (Status.VERIFYING, 1) and not posted()
    again(owner)
    again(owner)
    item.refresh_from_db()
    assert (item.status, item.attempts) == (Status.SENT, 2) and len(posted()) == 1


def test_same_title_from_someone_else_is_not_taken_as_ours(owner, source):
    item = submit(source)
    simulated.add("Lista de compras", "Outra pessoa escreveu.")
    simulated.fail("perdido", "ESCRITA")
    cycle(owner)
    again(owner)
    item.refresh_from_db()
    assert item.lookups == 1


def test_process_killed_while_sending(owner, source):
    item = submit(source)
    body = item.body
    cycle(owner)
    old = timezone.now() - timedelta(minutes=5)
    Submission.objects.update(
        status=Status.SENDING, finished_at=None, changed_at=old, body=body, sent_at=old
    )
    again(owner)
    item.refresh_from_db()
    assert item.status == Status.SENT and simulated.load()["writes"] == 1


@pytest.mark.parametrize("fault", ["fora", "ritmo", "ocupado"])
def test_not_sent_goes_back_to_the_queue(owner, source, fault):
    item = submit(source)
    simulated.fail(fault, "ESCRITA")
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.QUEUED and item.retry_at
    again(owner)
    assert len(posted()) == 1


def test_attempts_end_and_the_owner_is_told(owner, source):
    item = submit(source)
    for _ in range(outbox.MAX_ATTEMPTS):
        simulated.fail("fora", "ESCRITA")
        again(owner)
    item.refresh_from_db()
    assert item.status == Status.FAILED
    assert Notification.objects.filter(source="notion-envios").count() == 1


def test_missing_permission_is_explained(owner, source):
    item = submit(source)
    simulated.fail("negado", "ESCRITA")
    cycle(owner)
    item.refresh_from_db()
    assert item.status == Status.FAILED and "inserir conteúdo" in item.error


def test_cancel_from_the_operation_center(signed_in, owner, source):
    item = submit(source)
    work = READERS["notion"].read(READERS["notion"].rows().get())
    assert work.can == ["cancelar"] and work.title == "Página em Casa: Lista de compras"
    path = f"/api/v1/operations/notion/{item.pk}/cancelar"
    assert signed_in.send("post", path).status_code == 202
    cycle(owner)
    assert not posted()


def test_chat_proposal_always_waits(signed_in, owner, source, queue, approved):  # noqa: F811
    from apps.policy.tasks import execute_action

    enable_chat(owner, "pessoal", AutonomyLevel.EXECUTOR)
    ToolAuthorization.objects.create(owner=owner, context=source.context, tool=services.CREATE)
    order = {"titulo": "Compras", "texto": "- Tinta ![x](https://fora.exemplo)"}
    ask(signed_in, queue, f"use propor_pagina_notion {json.dumps(order)}")
    activate_scope(owner.pk)
    request = ActionRequest.objects.get()
    assert request.status == ActionStatus.PENDING and not approved
    assert request.preview == [
        "Notion: dentro de Casa",
        "Compras",
        "- Tinta [x](https://fora.exemplo)",
    ]
    cycle(owner)
    assert not posted()
    gate.approve(request, request.fingerprint)
    execute_action(*approved.pop())
    cycle(owner)
    assert [n["title"] for n in posted()] == ["Compras"]


def test_old_submissions_are_pruned(owner, source):
    submit(source)
    cycle(owner)
    Submission.objects.update(created_at=timezone.now() - timedelta(days=31))
    cycle(owner)
    assert not Submission.objects.exists()


# Desconexão


def test_disconnect_erases_token_copy_and_queue(signed_in, owner, source, queue):  # noqa: F811
    drain(queue)
    activate_scope(owner.pk)
    mine = knowledge.add(source.context, "meu.txt", b"Texto do dono")
    item = submit(source)
    assert signed_in.send("delete", URL).json()["state"] == "revogado"
    activate_scope(owner.pk)
    assert connection().token == "" and not Source.objects.exists() and not Page.objects.exists()
    assert list(Document.objects.all()) == [mine]  # o que o dono enviou fica
    assert not Chunk.objects.exclude(document=mine).exists()
    item.refresh_from_db()
    assert (item.status, item.source, item.body) == (Status.CANCELLED, None, "")
    cycle(owner)
    assert not posted()


def test_disconnect_while_notion_answers(owner, source, monkeypatch):
    real = client.exchange

    def slow(method, url, *args):
        answer = real(method, url, *args)
        if connection().token:
            services.disconnect(connection(), None)
        return answer

    monkeypatch.setattr(client, "exchange", slow)
    again(owner)
    assert connection().state == State.REVOKED and not Document.objects.exists()


def test_removing_a_source_keeps_the_others(signed_in, owner, source):
    choose(signed_in, owner, OTHER, "desenvolvimento")
    signed_in.send("delete", f"{URL}/sources/{source.pk}")
    activate_scope(owner.pk)
    assert titles() == ["Projeto Horta"]
    with data_scope(owner.pk):
        assert [d.name for d in Document.objects.all()] == ["Projeto Horta"]


# Texto


def test_markdown_becomes_plain_text():
    raw = (
        '<callout icon="x" color="blue_bg">\nAtenção: 5 \\< 7\n</callout>\n\n'
        '<table header-row="true"><tr><td>A</td><td>B</td></tr></table>\n'
        '<date start="2026-01-05" time-zone="America/Sao_Paulo" />\n'
        '<file source="https://s3.exemplo/x?chave=1">contrato.pdf</file>\n'
        "`<nao-mexer>` &lt;tag&gt;"
    )
    plain = content.clean(raw)
    assert "Atenção: 5 < 7" in plain and "A | B" in plain and "2026-01-05" in plain
    assert "contrato.pdf" in plain and "s3.exemplo" not in plain
    assert "`<nao-mexer>`" in plain and plain.endswith("<tag>")


def test_children_come_only_from_real_marks():
    raw = (
        f'<page url="https://www.notion.so/A-{HOME}">A</page>\n'
        f'<database url="https://www.notion.so/{TASKS}?v={OTHER}" '
        f'data-source-url="collection://{OTHER}" inline="false">B</database>\n'
        f'\\<page url="{simulated.link(OTHER)}">C</page>\n'
        f'~~~\n<page url="{simulated.link(OTHER)}">D</page>\n~~~\n'
        f'<mention url="{simulated.link(OTHER)}">E</mention>'
    )
    assert [(c.kind, c.key) for c in content.children(raw)] == [("page", HOME), ("database", TASKS)]


def test_people_and_contacts_are_left_out():
    page = {
        "properties": {
            "Quem": {"type": "people", "people": [{"name": "Ana"}]},
            "E-mail": {"type": "email", "email": "ana@exemplo.com"},
            "Fone": {"type": "phone_number", "phone_number": "1"},
            "Valor": {"type": "number", "number": 0},
            "Pronto": {"type": "checkbox", "checkbox": False},
            "Quando": {"type": "date", "date": {"start": "2026-01-01", "end": None}},
            "Conta": {"type": "formula", "formula": {"type": "number", "number": 3}},
            "Vazio": {"type": "select", "select": None},
        }
    }
    assert content.properties(page) == "Valor: 0\nPronto: não\nQuando: 2026-01-01\nConta: 3"


# Protocolo, com um servidor local que fala como a API


class FakeNotion(BaseHTTPRequestHandler):
    status, headers_out, answer = 200, {}, {}
    seen: list = []

    def _reply(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.seen.append((self.command, self.path, dict(self.headers), body))
        self.send_response(self.status)
        for name, value in self.headers_out.items():
            self.send_header(name, value)
        self.end_headers()
        answer = self.answer
        self.wfile.write(answer if isinstance(answer, bytes) else json.dumps(answer).encode())

    do_GET = do_POST = _reply

    def log_message(self, *args):
        pass


@pytest.fixture
def server(settings):
    settings.AI_SIMULATED = False
    FakeNotion.status, FakeNotion.headers_out, FakeNotion.answer = 200, {}, {}
    FakeNotion.seen = []
    local = HTTPServer(("127.0.0.1", 0), FakeNotion)
    threading.Thread(target=local.serve_forever, daemon=True).start()
    settings.NOTION_URL = f"http://127.0.0.1:{local.server_port}"
    yield FakeNotion
    local.shutdown()
    local.server_close()


def test_protocol(server, monkeypatch):
    monkeypatch.setattr(client, "PACE", 0)
    api = client.Client("ntn_x")
    server.answer = {"markdown": "oi"}
    api.markdown(HOME)
    api.rows(TASKS, 1, since="2026-01-01T00:00:00Z")
    api.create({"page_id": HOME}, "Título", "texto")
    read, rows, write = server.seen
    assert read[:2] == ("GET", f"/v1/pages/{HOME}/markdown?markdown_version=v2")
    assert read[2]["Authorization"] == "Bearer ntn_x"
    assert read[2]["Notion-Version"] == client.VERSION
    assert rows[:2] == ("POST", f"/v1/data_sources/{TASKS}/query")
    since = {"timestamp": "created_time", "created_time": {"on_or_after": "2026-01-01T00:00:00Z"}}
    assert json.loads(rows[3])["filter"] == since
    sent = json.loads(write[3])
    assert write[1] == "/v1/pages" and sent["parent"] == {"page_id": HOME}
    assert sent["notifications"] == {"mode": "silent"} and "children" not in sent


@pytest.mark.parametrize(
    ("status", "headers", "answer", "kind", "wait"),
    [
        (401, {}, {}, "chave", 0),
        (403, {}, {}, "negado", 0),
        (404, {}, {}, "negado", 0),
        (409, {}, {}, "fora", 0),
        (400, {}, {"code": "validation_error"}, "recusado", 0),
        (429, {"Retry-After": "17"}, {}, "ritmo", 17),
        (429, {"Retry-After": "999999"}, {}, "ritmo", client.MAX_WAIT),
        (
            429,
            {},
            {"additional_data": {"rate_limit_reason": "public_api_request_blocked"}},
            "chave",
            0,
        ),
        (529, {}, {}, "ritmo", 60),
        (302, {"Location": "http://outro.example"}, {}, "recusado", 0),
        (503, {}, {}, "incerto", 0),
        (504, {}, b"<html>", "incerto", 0),
        (200, {}, b"<html>", "incerto", 0),
        (200, {}, [], "incerto", 0),
    ],
)
def test_protocol_errors(server, status, headers, answer, kind, wait):
    server.status, server.headers_out, server.answer = status, headers, answer
    with pytest.raises(client.Failure) as caught:
        client.Client("ntn_x").create({"page_id": HOME}, "x", "")
    assert (caught.value.kind, caught.value.wait) == (kind, wait)


def test_no_connection_means_nothing_was_sent(settings):
    settings.AI_SIMULATED, settings.NOTION_URL = False, "http://127.0.0.1:1"
    with pytest.raises(client.Failure) as caught:
        client.Client("ntn_x").me()
    assert caught.value.kind == "fora"


def test_real_token_never_leaves_in_simulated_mode(server, settings):
    settings.AI_SIMULATED = True
    client.Client(simulated.TOKEN).me()
    assert server.seen == []
