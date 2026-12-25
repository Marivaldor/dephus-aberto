"""Anexos do chat e envio repetido, que o aplicativo usa quando a rede falha no meio."""

import uuid

import pytest

from apps.chat import services as chat
from apps.chat.models import Attachment, Conversation, Message, Role
from apps.contexts.models import Context
from apps.core.db import activate_scope
from apps.knowledge import services
from tests.test_chat import configure, last_reply
from tests.test_knowledge import drain, queue, service, stored, upload  # noqa: F401

PATH = "/api/v1/contexts/{}/conversations"


def code(path):
    return path.rsplit("/", 1)[1]


def begin(browser, text, files=(), context="pessoal", **extra):
    body = {"content": text, "attachments": list(files), **extra}
    return browser.send("post", PATH.format(context), body)


def answer(browser, queue, conversation):  # noqa: F811
    drain(queue)
    return last_reply(browser, conversation)


def prompt_of(owner, conversation):
    activate_scope(owner.pk, Context.objects.get(slug="pessoal").pk)
    reply = Message.objects.filter(conversation=conversation, role=Role.ASSISTANT).last()
    return str(chat.build_prompt(reply))


def test_attachment_reaches_the_model_even_without_similar_words(signed_in, owner, queue):  # noqa: F811
    configure(owner)
    file = code(stored(signed_in, queue, "A garantia vale 12 meses."))
    conversation = begin(signed_in, "Que horas são agora?", [file]).json()["id"]
    reply = answer(signed_in, queue, conversation)
    assert [f["name"] for f in reply["files"]] == ["manual.pdf"]
    question = signed_in.get(f"/api/v1/conversations/{conversation}").json()["messages"][0]
    assert question["attachments"] == [{"document": file, "name": "manual.pdf"}]
    # O anexo segue valendo na pergunta seguinte da mesma conversa.
    path = f"/api/v1/conversations/{conversation}/messages"
    assert signed_in.send("post", path, {"content": "E amanhã?"}).status_code == 201
    assert len(answer(signed_in, queue, conversation)["files"]) == 1
    # E não vaza para outra conversa.
    other = begin(signed_in, "Que horas são agora?").json()["id"]
    assert answer(signed_in, queue, other)["files"] == []


def test_large_attachment_brings_the_closest_part_and_says_it_is_partial(signed_in, owner, queue):  # noqa: F811
    configure(owner)
    pages = [f"Capítulo {n} sobre assunto comum. " * 60 for n in range(40)]
    pages[33] = "A garantia vale 12 meses. " * 20
    file = code(stored(signed_in, queue, "\f".join(pages)))
    conversation = begin(signed_in, "Qual a garantia?", [file]).json()["id"]
    text = prompt_of(owner, conversation)
    assert "Só uma parte coube" in text and "A garantia vale 12 meses" in text
    assert "Capítulo 0 " in text and "Capítulo 39 " not in text
    found, partial = services.attached(
        Context.objects.get(slug="pessoal"), "garantia", [uuid.UUID(file)]
    )
    assert partial and sum(len(c.text.encode()) for c in found) <= services.ATTACHED_BYTES


def test_refused_attachments(signed_in, owner, queue):  # noqa: F811
    configure(owner)
    ready = stored(signed_in, queue, "A garantia vale 12 meses.")
    signed_in.send("patch", ready, {"use_in_chat": False})
    waiting = upload(signed_in, "Outro texto", name="novo.pdf").json()["id"]
    elsewhere = code(stored(signed_in, queue, "De outro contexto", context="desenvolvimento"))
    for file in (code(ready), waiting, elsewhere, str(uuid.uuid4()), "x"):
        if file == waiting:
            queue.clear()
            waiting = upload(signed_in, "Mais um texto", name="mais.pdf").json()["id"]
            file = waiting
        assert begin(signed_in, "Oi", [file]).status_code == 400, file
    assert begin(signed_in, "Oi", [str(uuid.uuid4())] * 6).status_code == 400
    activate_scope(owner.pk)
    assert not Conversation.objects.exists() and not Attachment.objects.exists()


def test_file_turned_off_or_deleted_leaves_the_conversation(signed_in, owner, queue):  # noqa: F811
    configure(owner)
    path = stored(signed_in, queue, "A garantia vale 12 meses.")
    conversation = begin(signed_in, "Resuma", [code(path)]).json()["id"]
    assert "garantia vale" in prompt_of(owner, conversation)
    signed_in.send("patch", path, {"use_in_chat": False})
    assert "garantia vale" not in prompt_of(owner, conversation)
    assert signed_in.send("delete", path).status_code == 204
    messages = signed_in.get(f"/api/v1/conversations/{conversation}").json()["messages"]
    assert messages[0]["attachments"] == []


def test_repeated_send_does_not_ask_twice(signed_in, owner, queue):  # noqa: F811
    configure(owner)
    sent = str(uuid.uuid4())
    first = begin(signed_in, "Oi", client_id=sent)
    again = begin(signed_in, "Oi", client_id=sent)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"] and len(queue) == 1
    conversation = first.json()["id"]
    answer(signed_in, queue, conversation)
    path, sent = f"/api/v1/conversations/{conversation}/messages", str(uuid.uuid4())
    first = signed_in.send("post", path, {"content": "E aí?", "client_id": sent})
    # Mesmo com a resposta em andamento, a repetição recebe a mesma pergunta e a mesma resposta.
    again = signed_in.send("post", path, {"content": "E aí?", "client_id": sent})
    assert (first.status_code, again.status_code) == (201, 200)
    assert [m["id"] for m in first.json()] == [m["id"] for m in again.json()]
    assert len(queue) == 1
    activate_scope(owner.pk)
    assert Message.objects.count() == 4


@pytest.mark.parametrize("reuse", ["true", ""])
def test_same_file_can_be_sent_again_when_asked(signed_in, queue, reuse):  # noqa: F811
    from django.core.files.uploadedfile import SimpleUploadedFile

    path = code(stored(signed_in, queue, "A garantia vale 12 meses."))
    body = {"file": SimpleUploadedFile("manual.pdf", b"A garantia vale 12 meses."), "reuse": reuse}
    response = signed_in.client.post(
        "/api/v1/contexts/pessoal/documents", body, headers=signed_in._headers()
    )
    if reuse:
        assert response.json()["id"] == path
    else:
        assert response.status_code == 400
