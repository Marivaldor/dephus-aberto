from datetime import date, timedelta

import pytest

from apps.ai.errors import AIError
from apps.ai.models import UsageRecord
from apps.audit.models import AuditEvent
from apps.chat import tasks
from apps.chat.models import Conversation, MemoryUse
from apps.contexts.models import Context
from apps.core.db import activate_scope, data_scope
from apps.memory import suggestions
from apps.memory.models import ForgottenMemory, MemoryItem
from tests.test_chat import configure, last_reply, start

BASE = "/api/v1/contexts/pessoal/memories"


@pytest.fixture(autouse=True)
def queue(monkeypatch, settings):
    settings.AI_SIMULATED = True
    jobs = []
    for task in (tasks.generate_reply, tasks.suggest_memories):
        monkeypatch.setattr(task, "delay", lambda *args, task=task: jobs.append((task, args)))
    return jobs


def drain(queue):
    while queue:
        task, args = queue.pop(0)
        task(*args)


def add(browser, text, context="pessoal", **fields):
    data = {"kind": "fato", "text": text, **fields}
    response = browser.send("post", f"/api/v1/contexts/{context}/memories", data)
    assert response.status_code == 201, response.content
    return response.json()


def listed(browser, status="", context="pessoal"):
    return browser.get(f"/api/v1/contexts/{context}/memories?status={status}").json()


def ask(browser, queue, text, context="pessoal"):
    conversation = start(browser, text, context)
    drain(queue)
    return last_reply(browser, conversation)


def test_preference_from_one_conversation_is_used_in_another(signed_in, owner, queue):
    configure(owner)
    first = start(signed_in, "Prefiro reuniões pela manhã")
    drain(queue)
    [suggested] = listed(signed_in, "sugerida")
    assert suggested["origin_conversation"] == first
    # Antes da confirmação, nada é usado.
    assert ask(signed_in, queue, "Qual o melhor horário?")["memories"] == []

    confirmed = signed_in.send("post", f"/api/v1/memories/{suggested['id']}/confirm", {})
    assert confirmed.json()["status"] == "ativa"
    reply = ask(signed_in, queue, "Qual o melhor horário?")
    assert "Prefiro reuniões pela manhã" in reply["content"]
    assert [(m["id"], m["origin_conversation"]) for m in reply["memories"]] == [
        (suggested["id"], first)
    ]
    activate_scope(owner.pk)
    assert UsageRecord.objects.filter(agent="memoria", task="sugestao").exists()


def test_deleted_memory_is_never_used_or_suggested_again(signed_in, owner, queue):
    configure(owner)
    item = add(signed_in, "Prefiro café sem açúcar", kind="preferencia")
    assert ask(signed_in, queue, "O que eu bebo?")["memories"]
    assert signed_in.send("delete", f"/api/v1/memories/{item['id']}").status_code == 204
    reply = ask(signed_in, queue, "O que eu bebo?")
    assert reply["memories"] == [] and "açúcar" not in reply["content"]
    ask(signed_in, queue, "prefiro cafe sem ACUCAR!")
    assert listed(signed_in) == []
    activate_scope(owner.pk)
    assert not MemoryUse.objects.exists()
    assert not any("açúcar" in str(e.details) + e.target for e in AuditEvent.objects.all())
    # Se o dono escrever de novo, vale a vontade dele.
    add(signed_in, "Prefiro café sem açúcar")
    activate_scope(owner.pk)
    assert not ForgottenMemory.objects.exists()


def test_contradiction_goes_to_review_and_keeps_the_old_one(signed_in, owner, queue):
    configure(owner)
    old = add(signed_in, "Prefiro reuniões à tarde", kind="preferencia")
    ask(signed_in, queue, "Agora prefiro reuniões de manhã")
    [new] = listed(signed_in, "sugerida")
    assert new["conflicts_with"] == old["id"]
    assert [m["id"] for m in listed(signed_in, "ativa")] == [old["id"]]
    signed_in.send("post", f"/api/v1/memories/{new['id']}/confirm", {"replace": True})
    [replaced] = listed(signed_in, "substituida")
    assert (replaced["id"], replaced["replaced_by"]) == (old["id"], new["id"])
    assert replaced["replaced_at"]
    assert [m["id"] for m in ask(signed_in, queue, "E as reuniões?")["memories"]] == [new["id"]]
    assert (
        signed_in.send(
            "patch", f"/api/v1/memories/{old['id']}", {"text": "outra coisa"}
        ).status_code
        == 400
    )


def test_expired_memory_is_not_used(signed_in, owner, queue):
    configure(owner)
    yesterday = (date.today() - timedelta(days=2)).isoformat()
    add(signed_in, "Viagem marcada para Recife", valid_until=yesterday)
    assert ask(signed_in, queue, "Quando viajo para Recife?")["memories"] == []


def test_most_relevant_memories_fit_first(signed_in, owner, queue, monkeypatch):
    monkeypatch.setattr("apps.memory.services.PROMPT_ITEMS", 1)
    configure(owner)
    add(signed_in, "O servidor de backup fica na sala 2")
    add(signed_in, "O carro é um sedã prata", importance=5)
    reply = ask(signed_in, queue, "Você lembra onde está o servidor?")
    assert [m["text"] for m in reply["memories"]] == ["O servidor de backup fica na sala 2"]


def test_no_leak_between_contexts(signed_in, owner, other_user, queue):
    configure(owner)
    item = add(signed_in, "Contrato fictício do cliente Alfa", context="profissional")
    reply = ask(signed_in, queue, "Fale do contrato do cliente Alfa", context="empresa")
    assert reply["memories"] == [] and "fictício" not in reply["content"]
    assert listed(signed_in, context="empresa") == []
    crossed = signed_in.send(
        "post",
        "/api/v1/contexts/empresa/memories",
        {"kind": "fato", "text": "Tentativa", "replaces": item["id"]},
    )
    assert crossed.status_code == 400
    exported = signed_in.get("/api/v1/contexts/empresa/memories/export").content.decode()
    assert "Alfa" not in exported
    # Importar em outro contexto cria uma memória nova e não toca na original.
    content = signed_in.get("/api/v1/contexts/profissional/memories/export").content.decode()
    url = "/api/v1/contexts/empresa/memories/import"
    [entry] = signed_in.send("post", url, {"content": content.replace("Contrato", "Acordo")}).json()
    assert (entry["state"], entry["current_text"]) == ("nova", None)
    with data_scope(owner.pk, Context.objects.get(slug="empresa").pk):
        assert not MemoryItem.objects.exists()
    with data_scope(other_user.pk):
        assert not MemoryItem.objects.exists()


def test_blocked_context_never_sends_a_suggestion_request(signed_in, owner, monkeypatch):
    configure(owner, primary="deepseek:deepseek-flash")
    monkeypatch.setattr("apps.ai.clients.build", lambda *a: pytest.fail("chamou o provedor"))
    with data_scope(owner.pk):
        context = Context.objects.get(slug="profissional")
    with pytest.raises(AIError, match="bloqueada"):
        suggestions.suggest(owner.pk, context.pk, None, "Prefiro planilhas simples")


def test_suggestions_can_be_turned_off(signed_in, owner, queue):
    configure(owner)
    signed_in.confirm_code()
    response = signed_in.send("patch", "/api/v1/contexts/pessoal", {"suggest_memories": False})
    assert response.status_code == 200, response.content
    ask(signed_in, queue, "Prefiro planilhas simples")
    assert listed(signed_in) == []


def test_export_and_import_with_comparison(signed_in, owner):
    same = add(signed_in, "Reunião de equipe às segundas", kind="fato")
    old = add(signed_in, "Prefiro relatórios curtos", kind="preferencia", importance=4)
    gone = add(signed_in, "Projeto antigo encerrado")
    signed_in.send("delete", f"/api/v1/memories/{gone['id']}")
    response = signed_in.get(f"{BASE}/export")
    assert response["Content-Type"].startswith("text/markdown")
    content = response.content.decode().replace("relatórios curtos", "relatórios de uma página")
    content += "\n## Objetivo\n\n- Aprender <b>inglês</b>\n- Projeto antigo encerrado\n"

    entries = {
        e["text"]: e for e in signed_in.send("post", f"{BASE}/import", {"content": content}).json()
    }
    states = {text: e["state"] for text, e in entries.items()}
    assert states == {
        same["text"]: "igual",
        "Prefiro relatórios de uma página": "alterada",
        "Aprender <b>inglês</b>": "nova",
        "Projeto antigo encerrado": "excluida",
    }
    assert len(listed(signed_in)) == 2  # comparar não grava nada

    chosen = [e["key"] for e in entries.values() if e["state"] in ("alterada", "nova")]
    result = signed_in.send("post", f"{BASE}/import", {"content": content, "selected": chosen})
    assert result.json() == {"imported": 2}
    active = {m["text"]: m for m in listed(signed_in, "ativa")}
    assert active["Prefiro relatórios de uma página"]["importance"] == 4
    assert active["Aprender <b>inglês</b>"]["kind"] == "objetivo"
    [replaced] = listed(signed_in, "substituida")
    assert replaced["id"] == old["id"]


def test_memory_survives_deleting_its_conversation(signed_in, owner, queue):
    configure(owner)
    conversation = start(signed_in, "Prefiro reuniões pela manhã")
    drain(queue)
    assert signed_in.send("delete", f"/api/v1/conversations/{conversation}").status_code == 204
    activate_scope(owner.pk)
    assert not Conversation.objects.exists()
    assert len(listed(signed_in)) == 1


@pytest.mark.parametrize(
    "answer",
    ["", "não sei", "{quebrado", '{"memorias": "x"}', '{"memorias": [{"tipo": "ordem"}, 3]}', "[]"],
)
def test_bad_model_output_is_ignored(answer):
    assert suggestions.parse(answer) == []


def test_model_output_is_limited_and_secrets_are_refused():
    item = '{"tipo": "fato", "texto": "A cor favorita é azul"}'
    answer = f'```json\n{{"memorias": [{", ".join([item] * 9)}]}}\n```'
    assert len(suggestions.parse(answer)) == suggestions.LIMIT
    for text in ("A senha do e-mail é abc", "Usa a api key 123", "Cartão 4111 1111 1111 1111"):
        assert suggestions.SECRET.search(text)


def test_duplicate_is_refused(signed_in):
    add(signed_in, "Trabalha com TI")
    again = signed_in.send("post", BASE, {"kind": "fato", "text": "trabalha com  ti."})
    assert again.status_code == 400


def test_general_stop_blocks_suggestions(signed_in, owner, queue):
    configure(owner)
    signed_in.send("post", "/api/v1/stop")
    reply = ask(signed_in, queue, "Prefiro planilhas simples")
    assert reply["status"] == "done"  # o chat é um pedido seu e continua
    assert listed(signed_in) == []
