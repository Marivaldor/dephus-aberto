"""Leitura do código e da issue para uma correção, sempre a pedido do dono, e os pedidos de ramo e
de pull request. Merge e deploy não existem aqui de propósito."""

import base64
import json
import re
from urllib.parse import quote

from apps.core.crypto import decrypt
from apps.core.db import data_scope
from apps.github.client import Client, Failure, expect
from apps.github.models import Connection, Purpose, Repository, State, Status, Submission
from apps.github.outbox import same_repository
from apps.github.services import Refused, enqueue, writable

PUSH = "github.enviar-ramo"
PULL = "github.abrir-pull-request"
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
BRANCH = re.compile(r"dephus/[a-z0-9-]{1,60}")


def _sha(value) -> str:
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise Failure("incerto", "O GitHub devolveu uma resposta inválida.")
    return value


def copy(owner_id, repository_id, issue: int | None, collector, beat) -> dict:
    """Copia a ponta do ramo principal e o texto da issue. `beat` é chamado a cada arquivo e pode
    interromper. Nenhuma transação fica aberta durante as leituras."""
    with data_scope(owner_id):
        connection = Connection.objects.filter(owner_id=owner_id, state=State.CONNECTED).first()
        repository = Repository.objects.filter(pk=repository_id).first()
    if connection is None or repository is None:
        raise Refused("O GitHub não está conectado, ou o repositório saiu do Dephus.")
    api = Client(decrypt(connection.token))
    found = same_repository(api, repository)
    name, branch = found["full_name"], str(found["default_branch"])
    problem = _issue(api, name, issue) if issue else None
    ref = expect(api.get(f"/repos/{name}/git/ref/heads/{quote(branch)}"), dict)
    commit = _sha(expect(ref.get("object"), dict).get("sha"))
    tree = _sha(expect(api.get(f"/repos/{name}/git/commits/{commit}"), dict)["tree"]["sha"])
    listing = expect(api.get(f"/repos/{name}/git/trees/{tree}", recursive=1), dict)
    if listing.get("truncated"):
        raise Refused("O repositório é grande demais para copiar.")
    modes = {}
    wanted = []
    for row in expect(listing.get("tree"), list):
        if row.get("type") == "blob" and row.get("mode") in ("100644", "100755"):
            if collector.wants(row["path"], row.get("size", 0)):
                wanted.append(row)
        elif row.get("mode") in ("120000", "160000"):
            collector.skip(row["path"], "é um atalho ou outro repositório")
    collector.check(len(wanted))
    for row in wanted:
        beat()
        blob = expect(api.get(f"/repos/{name}/git/blobs/{_sha(row['sha'])}"), dict)
        collector.add(row["path"], base64.b64decode(str(blob.get("content", ""))))
        if row["mode"] == "100755":
            modes[row["path"]] = "100755"
    base = {"branch": branch, "commit": commit, "tree": tree}
    return {**collector.result(), "modes": modes, "base": base, "problem": problem}


def _issue(api: Client, name: str, number: int) -> dict:
    found = expect(api.get(f"/repos/{name}/issues/{number}"), dict)
    return {
        "title": str(found.get("title", "")).replace("\0", "")[:200],
        "text": str(found.get("body") or "").replace("\0", "")[:10_000],
    }


def pushable(name: str) -> Repository:
    repository = writable(name)
    if not repository.can_push:
        raise Refused("O envio de código a este repositório está desligado na tela do GitHub.")
    return repository


def submissions(reference: str):
    return Submission.objects.filter(reference=reference).order_by("created_at")


# Chamadas só pelo portão, depois da aprovação. Nada sai daqui; o worker envia.


def queue_branch(context, arguments) -> str:
    body = {key: arguments[key] for key in ("base", "ramo", "mensagem", "arquivos")}
    return enqueue(
        context,
        arguments,
        Purpose.BRANCH,
        arguments["ramo"],
        json.dumps(body, ensure_ascii=False),
        find=pushable,
    )


def queue_pull(context, arguments) -> str:
    sent = submissions(arguments["referencia"]).filter(
        purpose=Purpose.BRANCH, status=Status.SENT, title=arguments["ramo"]
    )
    if not sent.exists():
        return "Nada foi enviado. O ramo ainda não está no GitHub."
    body = {key: arguments[key] for key in ("ramo", "base", "texto")}
    return enqueue(
        context,
        arguments,
        Purpose.PULL,
        arguments["titulo"],
        json.dumps(body, ensure_ascii=False),
        find=pushable,
    )
