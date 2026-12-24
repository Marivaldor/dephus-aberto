import json
import threading
import uuid
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from django.utils import timezone

from apps.ai.models import AISettings
from apps.audit.models import AuditEvent
from apps.briefing import services as briefing
from apps.chat import tasks as chat_tasks
from apps.chat.models import Conversation, Message
from apps.contexts.models import AutonomyLevel, Context
from apps.core.db import activate_scope
from apps.notifications import services as notifications
from apps.notifications.models import Kind, Notification, NotificationSettings
from apps.policy import gate, tools
from apps.policy.models import ActionRequest
from apps.policy.models import Status as ActionStatus
from apps.policy.tasks import execute_action
from apps.telegram import client, inbox, outbox, poller, simulated
from apps.telegram.models import Connection, Delivery, State, Status
from apps.todo.models import Task

TOKEN = "123456:abcdefghijklmnopqrstuvwxyz0123"
URL = "/api/v1/telegram"


@pytest.fixture(autouse=True)
def fast(monkeypatch, settings, owner):
    settings.AI_SIMULATED = True
    monkeypatch.setattr(poller, "WAIT", 0)
    monkeypatch.setattr(poller, "WAIT_BUSY", 0)
    monkeypatch.setattr(outbox, "PACE", 0)
    simulated.reset()
    NotificationSettings.objects.create(
        owner=scoped(owner), quiet_start="00:00", quiet_end="00:00", daily_limit=100
    )
    yield
    simulated.reset()


@pytest.fixture
def replies(monkeypatch):
    jobs = []
    monkeypatch.setattr(chat_tasks.generate_reply, "delay", lambda *args: jobs.append(args))
    return jobs


@pytest.fixture(autouse=True)
def actions(monkeypatch):
    jobs = []
    monkeypatch.setattr(execute_action, "delay", lambda *args: jobs.append(args))
    return jobs


def scoped(owner):
    activate_scope(owner.pk)
    return owner


def cycle(owner, times=1):
    for _ in range(times):
        poller.cycle(owner.pk)
    activate_scope(owner.pk)


def connection(owner):
    return Connection.objects.get(owner=scoped(owner))


def put_token(browser, owner, token=TOKEN):
    browser.confirm_code()
    answer = browser.send("put", URL, {"token": token})
    assert answer.status_code == 200, answer.content
    cycle(owner)
    return answer.json()


@pytest.fixture
def linked(signed_in, owner):
    put_token(signed_in, owner)
    code = signed_in.send("post", f"{URL}/code").json()["code"]
    simulated.write(f"/start {code}")
    cycle(owner)
    assert connection(owner).state == State.LINKED
    return signed_in


def allow(browser, slug="pessoal", **changes):
    answer = browser.send("patch", f"{URL}/contexts/{slug}", changes)
    assert answer.status_code == 200, answer.content


def context(owner, slug="pessoal"):
    return Context.objects.get(owner=scoped(owner), slug=slug)


def notify(owner, title="Consulta amanhã", slug="pessoal", **options):
    options = {"kind": Kind.ALERT, "source": "teste", "body": "Às 9 horas.", **options}
    return notifications.notify(context(owner, slug), title=title, **options)


def last():
    return simulated.messages()[-1]


def labels(message):
    return [button["text"] for button in message["buttons"]]


def propose(owner, title="Comprar tinta", tool="tarefas.criar"):
    Context.objects.filter(owner=scoped(owner)).update(autonomy_level=AutonomyLevel.COPILOT)
    arguments = {"titulo": title, "prazo": None, "notas": ""}
    reference = uuid.uuid4()
    request = gate.propose(
        context(owner),
        tool,
        arguments,
        summary=f"Criar a tarefa {title}",
        preview=[f"Título: {title}"],
        source="teste",
        reference=reference,
    )
    notify(owner, "Pedido", kind=Kind.APPROVAL, reference=reference)
    return request


# Vínculo


def test_changes_need_a_recent_code(signed_in, settings):
    signed_in.confirm_code()
    settings.ACCOUNT_REAUTHENTICATION_TIMEOUT = -1
    calls = [("put", ""), ("patch", ""), ("post", "/code"), ("patch", "/contexts/pessoal")]
    for method, path in calls:
        assert signed_in.send(method, URL + path, {"token": TOKEN}).status_code == 403
    assert not Connection.objects.exists()


def test_link_shows_state_without_secrets(signed_in, owner):
    assert signed_in.get(URL).json()["state_label"] == "Não configurado"
    answer = put_token(signed_in, owner)
    assert answer["state"] == State.CHECKING
    saved = connection(owner)
    assert saved.state == State.READY and TOKEN not in saved.token
    body = signed_in.send("post", f"{URL}/code").json()
    assert body["link"] == f"https://t.me/dephus_simulado_bot?start={body['code']}"
    assert body["code"] not in connection(owner).code_hash
    simulated.write(f"/start {body['code']}")
    cycle(owner)
    state = signed_in.get(URL)
    assert state.json()["state"] == "conectado" and state.json()["account"] == "Conta de teste"
    assert TOKEN not in state.content.decode() and body["code"] not in state.content.decode()
    assert "Conta vinculada" in last()["text"]
    trail = json.dumps(list(AuditEvent.objects.values("action", "target", "details")))
    assert "telegram.conta_vinculada" in trail
    assert TOKEN not in trail and body["code"] not in trail


def test_code_expires_and_works_once(signed_in, owner):
    put_token(signed_in, owner)
    code = signed_in.send("post", f"{URL}/code").json()["code"]
    Connection.objects.filter(owner=scoped(owner)).update(code_expires_at=timezone.now())
    simulated.write(f"/start {code}")
    cycle(owner)
    assert connection(owner).state == State.READY and connection(owner).refused_count == 1
    code = signed_in.send("post", f"{URL}/code").json()["code"]
    simulated.write(f"/start {code}")
    simulated.write(f"/start {code}", who=2000)
    cycle(owner)
    assert connection(owner).chat_id == 1000 and connection(owner).refused_count == 2


def test_strangers_and_groups_get_no_answer(linked, owner, replies):
    allow(linked, chat=True, content=True)
    before = len(simulated.messages())
    simulated.write("Olá", who=2000)
    simulated.write("/parar", who=2000)
    simulated.write("/parar", group=True)
    simulated.write("/start chute", who=2000)
    cycle(owner)
    assert len(simulated.messages()) == before and replies == []
    assert connection(owner).refused_count == 4 and not gate.is_stopped(owner.pk)
    notify(owner)
    cycle(owner)
    assert simulated.tap("Ver", who=2000)
    cycle(owner)
    assert "Consulta" not in last()["text"]


def test_new_account_replaces_the_old_one(linked, owner):
    linked.send("patch", URL, {"can_approve": True})
    code = linked.send("post", f"{URL}/code").json()["code"]
    simulated.write(f"/start {code}", who=3000)
    simulated.write("/parar", who=1000)
    cycle(owner)
    assert connection(owner).chat_id == 3000 and not connection(owner).can_approve
    assert not gate.is_stopped(owner.pk)


def test_bot_in_use_elsewhere_is_left_alone(signed_in, owner):
    put_token(signed_in, owner, TOKEN + "GANCHO")
    state = signed_in.get(URL).json()
    assert state["state"] == "suspenso" and "outro sistema" in state["error"]
    assert signed_in.send("post", f"{URL}/retry").json()["state"] == "conferindo"


def test_refused_token_is_erased(signed_in, owner):
    put_token(signed_in, owner, TOKEN + "RECUSADO")
    assert connection(owner).state == State.REVOKED and connection(owner).token == ""


# Avisos


def test_notice_hides_content_until_opened(linked, owner):
    allow(linked, content=True)
    notice = notify(owner)
    cycle(owner)
    assert last()["text"] == "Novo aviso do Dephus." and labels(last()) == ["Ver"]
    assert Delivery.objects.get().status == Status.SENT
    simulated.tap("Ver")
    cycle(owner)
    assert "Consulta amanhã" in last()["text"] and "Às 9 horas." in last()["text"]
    notice.refresh_from_db()
    assert notice.read_at
    cycle(owner, 2)
    assert Delivery.objects.count() == 1


def test_without_permission_there_is_no_content_nor_button(linked, owner):
    notify(owner)
    cycle(owner)
    assert labels(last()) == [] and "Consulta" not in last()["text"]
    allow(linked, notices=False)
    before = len(simulated.messages())
    notify(owner)
    cycle(owner)
    assert len(simulated.messages()) == before


def test_permission_is_checked_again_when_opening(linked, owner):
    allow(linked, content=True)
    notify(owner)
    cycle(owner)
    allow(linked, content=False)
    simulated.tap("Ver")
    cycle(owner)
    assert "Consulta" not in last()["text"]


def test_context_without_authorization_never_leaves(linked, owner):
    answer = linked.send("patch", f"{URL}/contexts/profissional", {"notices": True})
    assert answer.status_code == 400
    before = len(simulated.messages())
    notify(owner, "Segredo", slug="profissional", critical=True)
    cycle(owner)
    assert len(simulated.messages()) == before and not Delivery.objects.exists()


def test_authorized_context_still_starts_silent(linked, owner):
    Context.objects.filter(owner=scoped(owner), slug="profissional").update(
        authorization_reference="Parecer 1"
    )
    notify(owner, slug="profissional")
    cycle(owner)
    assert not Delivery.objects.exists()
    allow(linked, "profissional", content=False)
    cycle(owner)
    assert not Delivery.objects.exists()
    allow(linked, "profissional", notices=True)
    cycle(owner)
    assert Delivery.objects.count() == 1


def test_group_silence_and_read_notices(linked, owner):
    allow(linked, content=True)
    notify(owner, "Um")
    notify(owner, "Dois")
    notify(owner, "Lido").__class__.objects.filter(title="Lido").update(read_at=timezone.now())
    notify(owner, "Retido", defer=True)
    cycle(owner)
    assert last()["text"] == "2 avisos do Dephus."
    simulated.tap("Ver")
    cycle(owner)
    text = last()["text"]
    assert "Um" in text and "Dois" in text and "Retido" not in text and "Lido" not in text


def test_old_notices_are_not_sent_after_linking(linked, owner):
    old = notify(owner)
    Notification.objects.filter(pk=old.pk).update(delivered_at=timezone.now() - timedelta(days=2))
    cycle(owner)
    assert not Delivery.objects.exists()


def test_briefing_only_brings_allowed_contexts(linked, owner):
    allow(linked, content=True)
    today = timezone.localdate()
    Task.objects.create(owner=owner, context=context(owner), title="Pagar luz", due_date=today)
    Task.objects.create(
        owner=owner, context=context(owner, "empresa"), title="Contar estoque", due_date=today
    )
    simulated.write("/resumo")
    cycle(owner)
    text = last()["text"]
    assert "Pagar luz" in text and "Contar estoque" not in text and "não liberados" in text
    notify(owner, "Resumo do dia pronto", source=briefing.SOURCE)
    cycle(owner)
    simulated.tap("Ver")
    cycle(owner)
    assert "Pagar luz" in last()["text"]


# Aprovações


def run_actions(owner, actions):
    while actions:
        execute_action(*actions.pop(0))
    activate_scope(owner.pk)


def test_approval_runs_once_and_shows_the_result(linked, owner, actions):
    allow(linked, content=True)
    linked.send("patch", URL, {"can_approve": True})
    request = propose(owner)
    cycle(owner)
    assert last()["text"] == "Uma ação aguarda sua decisão."
    simulated.tap("Ver")
    cycle(owner)
    assert "Título: Comprar tinta" in last()["text"] and "Vale até" in last()["text"]
    simulated.tap("Aprovar")
    simulated.tap("Aprovar")
    cycle(owner)
    assert len(actions) == 1 and labels(last()) == []
    run_actions(owner, actions)
    cycle(owner)
    assert "Concluída" in last()["text"]
    assert Task.objects.filter(title="Comprar tinta").count() == 1
    trail = AuditEvent.objects.filter(target=str(request.pk)).values_list("action", flat=True)
    assert {"acao.aprovada", "telegram.acao_decidida", "acao.executada"} <= set(trail)


def test_approval_is_off_by_default_but_refusal_works(linked, owner, actions):
    allow(linked, content=True)
    request = propose(owner)
    cycle(owner)
    simulated.tap("Ver")
    cycle(owner)
    assert labels(last()) == ["Recusar"]
    item = Delivery.objects.get(action=request)
    forged = {"id": "1", "from": {"id": 1000}, "data": f"a:{item.pk.hex}"}
    forged["message"] = {"message_id": item.message_id, "chat": {"id": 1000}}
    simulated._receive(callback_query=forged)
    cycle(owner)
    request.refresh_from_db()
    assert request.status == ActionStatus.PENDING and actions == []
    simulated.tap("Recusar")
    cycle(owner)
    request.refresh_from_db()
    assert request.status == ActionStatus.REJECTED


@pytest.mark.parametrize("change", ["expired", "changed", "stopped"])
def test_stale_approval_does_nothing(linked, owner, actions, change):
    allow(linked, content=True)
    linked.send("patch", URL, {"can_approve": True})
    request = propose(owner)
    cycle(owner)
    simulated.tap("Ver")
    cycle(owner)
    if change == "expired":
        ActionRequest.objects.filter(pk=request.pk).update(expires_at=timezone.now())
    elif change == "changed":
        ActionRequest.objects.filter(pk=request.pk).update(fingerprint="outra")
    else:
        gate.stop(owner.pk)
    simulated.tap("Aprovar")
    cycle(owner)
    assert actions == [] and ActionRequest.objects.get(pk=request.pk).status == "pendente"


def test_destructive_action_is_only_approved_in_the_panel(linked, owner, actions):
    allow(linked, content=True)
    linked.send("patch", URL, {"can_approve": True})
    destructive = next(tool for tool in tools.all_tools() if tool.destructive)
    propose(owner, tool=destructive.key)
    simulated.write("/pendentes")
    cycle(owner, 2)
    simulated.tap("Ver")
    cycle(owner)
    assert labels(last()) == ["Recusar"] and "não pode ser desfeita" in last()["text"]


def test_stop_by_message_holds_notices(linked, owner):
    simulated.write("/parar")
    cycle(owner)
    assert gate.is_stopped(owner.pk) and "Parada geral ativada" in last()["text"]
    before = len(simulated.messages())
    notify(owner)
    cycle(owner)
    assert len(simulated.messages()) == before


# Conversa


@pytest.fixture
def talking(linked, owner):
    AISettings.objects.create(owner=scoped(owner), primary_model="simulado:fluente")
    allow(linked, chat=True)
    return linked


def test_question_is_answered_in_the_same_message(talking, owner, replies):
    simulated.write("Quais são meus prazos?")
    cycle(owner)
    cycle(owner)
    assert last()["text"] == "Pensando..."
    simulated.write("Outra")
    cycle(owner)
    assert "Ainda estou respondendo" in last()["text"] and len(replies) == 1
    chat_tasks.generate_reply(*replies.pop())
    cycle(owner)
    assert any("Você escreveu: Quais são" in m["text"] for m in simulated.messages())
    simulated.write("E amanhã?")
    cycle(owner)
    assert Conversation.objects.count() == 1 and Message.objects.count() == 4


def test_context_is_chosen_and_starts_another_conversation(talking, owner, replies):
    allow(talking, "empresa", chat=True)
    simulated.write("Olá")
    cycle(owner)
    assert labels(last()) == ["Pessoal", "Empresa"] and replies == []
    simulated.tap("Empresa")
    simulated.write("Olá")
    cycle(owner)
    assert Conversation.objects.get().context.slug == "empresa"
    allow(talking, "empresa", chat=False)
    simulated.write("Agora vai para o pessoal")
    cycle(owner)
    assert Conversation.objects.filter(context__slug="pessoal").count() == 1


def test_chat_is_off_by_default(linked, owner, replies):
    simulated.write("Olá")
    cycle(owner)
    assert "Nenhum contexto" in last()["text"] and not Conversation.objects.exists()


# Repetição, quedas e bloqueio


def test_repeated_update_is_handled_once(talking, owner, replies):
    saved = connection(owner)
    person = {"id": 1000, "is_bot": False}
    update = {"update_id": saved.offset + 5}
    update["message"] = {"from": person, "chat": {"id": 1000, "type": "private"}, "text": "Oi"}
    bot = client.bot(TOKEN)
    inbox.handle(owner.pk, saved.token, update, bot)
    inbox.handle(owner.pk, saved.token, update, bot)
    assert len(replies) == 1


def test_broken_update_does_not_block_the_next(linked, owner):
    simulated._receive(message={"chat": None})
    simulated._receive(callback_query={"id": "1", "from": {"id": 1000}, "data": "v:nada"})
    simulated.write("/ajuda")
    cycle(owner)
    assert "/resumo" in last()["text"]


@pytest.mark.parametrize(
    ("fault", "status", "again"),
    [(502, Status.UNCERTAIN, False), (403, Status.FAILED, False), (429, Status.QUEUED, True)],
)
def test_failed_send(linked, owner, fault, status, again):
    simulated.fail(fault)
    notify(owner)
    before = len(simulated.messages())
    cycle(owner)
    item = Delivery.objects.get()
    assert item.status == status and item.error
    Delivery.objects.update(retry_at=None)
    cycle(owner)
    assert len(simulated.messages()) == before + again


def test_send_interrupted_by_a_crash_is_not_repeated(linked, owner):
    notify(owner)
    mark = connection(owner).token
    outbox.collect(connection(owner))
    assert outbox._claim(owner.pk, mark)  # o processo cai antes de enviar
    before = len(simulated.messages())
    activate_scope(owner.pk)
    Delivery.objects.update(changed_at=timezone.now() - timedelta(minutes=5))
    cycle(owner)
    assert Delivery.objects.get().status == Status.UNCERTAIN
    assert len(simulated.messages()) == before


def test_edit_is_retried(talking, owner, replies):
    simulated.write("Olá")
    cycle(owner, 2)
    chat_tasks.generate_reply(*replies.pop())
    simulated.fail(502)
    cycle(owner)
    assert last()["text"] == "Pensando..."
    Delivery.objects.update(retry_at=None)
    cycle(owner)
    assert "Você escreveu: Olá" in last()["text"]


def test_disconnect_drops_everything(linked, owner):
    allow(linked, content=True)
    notify(owner)
    mark = connection(owner).token
    outbox.collect(connection(owner))
    answer = linked.send("delete", URL)
    assert answer.json()["state"] == "revogado" and answer.json()["account"] == ""
    assert connection(owner).token == "" and Delivery.objects.get().status == Status.CANCELLED
    with pytest.raises(poller.Gone):
        inbox.handle(owner.pk, mark, {"update_id": 10**9}, client.bot(TOKEN))
    simulated.write("/parar")
    assert poller.cycle(owner.pk) is False and not gate.is_stopped(scoped(owner).pk)
    assert not linked.get(URL).json()["contexts"][0]["content"]


def test_queued_send_can_be_cancelled_in_operations(linked, owner):
    notify(owner)
    outbox.collect(connection(owner))
    item = Delivery.objects.get()
    [line] = linked.get("/api/v1/operations?kind=telegram").json()["items"]
    assert line["can"] == ["cancelar"] and "Consulta" not in json.dumps(line)
    path = f"/api/v1/operations/telegram/{item.pk}/cancelar"
    assert linked.send("post", path).status_code < 300
    before = len(simulated.messages())
    cycle(owner)
    assert len(simulated.messages()) == before


def test_other_user_sees_nothing(linked, owner, other_user):
    activate_scope(other_user.pk)
    assert not Connection.objects.exists() and not Delivery.objects.exists()


# Protocolo


class FakeTelegram(BaseHTTPRequestHandler):
    status, answer, seen = 200, {}, []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.seen.append((self.path, body))
        self.send_response(self.status)
        self.end_headers()
        self.wfile.write(json.dumps(self.answer).encode())

    def log_message(self, *args):
        pass


@pytest.fixture
def server(settings):
    settings.AI_SIMULATED = False
    FakeTelegram.seen = []
    found = HTTPServer(("127.0.0.1", 0), FakeTelegram)
    threading.Thread(target=found.serve_forever, daemon=True).start()
    settings.TELEGRAM_URL = f"http://127.0.0.1:{found.server_port}"
    yield FakeTelegram
    found.shutdown()
    found.server_close()


def test_protocol(server):
    server.status, server.answer = 200, {"ok": True, "result": {"message_id": 7}}
    assert client.bot(TOKEN)("sendMessage", chat_id=1, text="Oi") == {"message_id": 7}
    assert server.seen == [(f"/bot{TOKEN}/sendMessage", {"chat_id": 1, "text": "Oi"})]


@pytest.mark.parametrize(
    ("status", "extra", "kind", "wait"),
    [
        (401, {}, "chave", 0),
        (403, {}, "bloqueado", 0),
        (409, {}, "conflito", 0),
        (429, {"parameters": {"retry_after": 17}}, "ritmo", 17),
        (400, {}, "recusado", 0),
        (502, {}, "incerto", 0),
    ],
)
def test_protocol_errors(server, status, extra, kind, wait):
    server.status, server.answer = status, {"ok": False, "description": TOKEN, **extra}
    with pytest.raises(client.Failure) as caught:
        client.bot(TOKEN)("getMe")
    assert (caught.value.kind, caught.value.wait) == (kind, wait)
    assert TOKEN not in str(caught.value)


def test_no_connection_means_nothing_was_sent(settings):
    settings.AI_SIMULATED, settings.TELEGRAM_URL = False, "http://127.0.0.1:1"
    with pytest.raises(client.Failure) as caught:
        client.bot(TOKEN)("getMe")
    assert caught.value.kind == "fora"


def test_real_token_never_leaves_in_simulated_mode(server, settings):
    settings.AI_SIMULATED = True
    client.bot(TOKEN)("getMe")
    assert server.seen == []


def test_two_readers_of_the_same_bot_suspend_the_connection(linked, owner, monkeypatch):
    def refuse(method, **params):
        raise client.Failure("conflito", "Outro programa está lendo as mensagens deste bot.")

    monkeypatch.setattr(client, "bot", lambda token: refuse)
    for _ in range(3):
        cycle(owner)
        Connection.objects.update(retry_at=None)
    assert connection(owner).state == State.BLOCKED
    assert poller.cycle(owner.pk) is False
