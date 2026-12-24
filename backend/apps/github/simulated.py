"""GitHub fictício para desenvolvimento e testes, guardado no cache. Não usa rede.

Responde nos mesmos endereços, com o mesmo formato e os mesmos códigos usados pelo cliente. O
comando `github_simulado` muda o que ele contém e provoca falhas."""

import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlsplit

from django.core.cache import cache

from apps.github.client import Failure

KEY = "github:simulado"
TTL = 7 * 86400
LOGIN = "dono-ficticio"


def _stamp(ago: timedelta = timedelta()) -> str:
    return f"{datetime.now(UTC) - ago:%Y-%m-%dT%H:%M:%SZ}"


def _person(login: str) -> dict:
    return {"id": sum(login.encode()), "login": login}


def _repository(number: int, name: str, private=True) -> dict:
    return {
        "id": number,
        "full_name": name,
        "private": private,
        "archived": False,
        "has_issues": True,
        "default_branch": "main",
        "html_url": f"https://github.com/{name}",
    }


def _initial() -> dict:
    app, site = "exemplo/aplicativo", "exemplo/site"
    state = {
        "login": LOGIN,
        "next": 100,
        "repositories": [_repository(501, app), _repository(502, site, private=False)],
        "issues": {"501": [], "502": []},
        "comments": [],
        "runs": {"501": [], "502": []},
        "faults": [],
        "denied": [],
        "writes": 0,
    }
    day = timedelta(days=1)
    _open(state, 501, 7, "Corrigir cálculo do frete", labels=["bug", "prioridade: alta"], ago=day)
    _open(state, 501, 8, "Melhorar a tela de busca", assigned=True, ago=2 * day)
    _open(state, 501, 9, "Atualizar dependências", pull="b" * 40, author="colega", review=True)
    _open(state, 502, 3, "Trocar a imagem da capa", pull="c" * 40, ago=9 * day)
    _run(state, 501, "Testes", "success")
    _run(state, 501, "Testes", "success", sha="b" * 40, branch="dependencias")
    return state


def _open(state, repository, number, title, *, pull="", ago=timedelta(), **options) -> dict:
    row = {
        "id": repository * 1000 + number,
        "number": number,
        "title": title,
        "body": options.get("body", ""),
        "state": "open",
        "user": _person(options.get("author", LOGIN)),
        "labels": [{"name": name} for name in options.get("labels", [])],
        "assignees": [_person(LOGIN)] if options.get("assigned") else [],
        "created_at": _stamp(ago),
        "updated_at": _stamp(ago),
    }
    if pull:
        row["pull_request"] = {"merged_at": None}
        row["draft"] = False
        row["head"] = {"sha": pull, "ref": options.get("branch", "dependencias")}
        row["requested_reviewers"] = [_person(LOGIN)] if options.get("review") else []
    state["issues"][str(repository)].append(row)
    return row


def _run(state, repository, name, conclusion, sha="a" * 40, branch="main") -> None:
    state["next"] += 1
    state["runs"][str(repository)].insert(
        0,
        {
            "id": state["next"],
            "name": name,
            "workflow_id": sum(name.encode()),
            "run_number": state["next"],
            "head_sha": sha,
            "head_branch": branch,
            "head_repository_id": repository,
            "status": "completed" if conclusion else "in_progress",
            "conclusion": conclusion or None,
            "updated_at": _stamp(),
        },
    )


def load() -> dict:
    return cache.get(KEY) or _initial()


def save(state: dict) -> None:
    cache.set(KEY, state, TTL)


def reset() -> None:
    cache.delete(KEY)


def answer(token: str, method: str, target: str, body: dict | None):
    if "RECUSADO" in token:
        return 401, {}, {"message": "Bad credentials"}
    state = load()
    parts = urlsplit(target)
    params = dict(parse_qsl(parts.query))
    fault = next((f for f in state["faults"] if f["method"] == method), None)
    if fault:
        state["faults"].remove(fault)
        save(state)
        if fault["kind"] == "fora":
            raise Failure("fora", "Sem conexão com o GitHub.")
        if fault["kind"] == "ritmo":
            return 429, {"retry-after": "2"}, {"message": "secondary rate limit"}
        if fault["kind"] == "chave":
            return 401, {}, {"message": "Bad credentials"}
        if fault["kind"] == "perdido":  # não chegou, e quem enviou não sabe
            raise Failure("incerto", "O GitHub não confirmou o pedido.")
    result = _route(state, method, parts.path, params, body or {})
    save(state)
    if fault:  # "incerto": chegou, mas a confirmação se perdeu
        raise Failure("incerto", "O GitHub não confirmou o pedido.")
    return result


def _route(state, method, path, params, body):
    if path == "/user":
        return 200, {}, _person(state["login"])
    if path == "/user/repos":
        return 200, {}, _page(state["repositories"], params)
    if not (match := re.fullmatch(r"/repos/([^/]+/[^/]+)(/.*)?", path)):
        return 404, {}, {"message": "Not Found"}
    found = next((r for r in state["repositories"] if r["full_name"] == match[1]), None)
    rest = match[2] or ""
    if found is None or any(rest.startswith(part) for part in state["denied"] if part):
        return 404, {}, {"message": "Not Found"}
    if not rest:
        return 200, {}, found
    rows = state["issues"][str(found["id"])]
    if rest == "/issues":
        return _create(state, found, body) if method == "POST" else _issues(rows, params)
    if rest == "/pulls":
        opened = [r for r in rows if "pull_request" in r and r["state"] == "open"]
        return 200, {}, _page(opened, params)
    if rest == "/actions/runs":
        runs = state["runs"][str(found["id"])]
        runs = [r for r in runs if params.get("branch") in (None, r["head_branch"])]
        return 200, {}, {"total_count": len(runs), "workflow_runs": _page(runs, params)}
    if comment := re.fullmatch(r"/issues/(\d+)/comments", rest):
        return _comments(state, found, int(comment[1]), method, body)
    return 404, {}, {"message": "Not Found"}


def _page(rows: list, params) -> list:
    size, page = int(params.get("per_page", 30)), int(params.get("page", 1))
    return rows[size * (page - 1) : size * page]


def _issues(rows, params):
    wanted = params.get("state", "open")
    found = [r for r in rows if wanted in ("all", r["state"])]
    found = [r for r in found if r["updated_at"] >= params.get("since", "")]
    key = "updated_at" if params.get("sort") == "updated" else "created_at"
    found.sort(key=lambda r: r[key], reverse=params.get("direction", "desc") == "desc")
    return 200, {}, _page(found, params)


def _create(state, repository, body):
    state["next"] += 1
    state["writes"] += 1
    number = state["next"]
    row = _open(state, repository["id"], number, body["title"], body=body.get("body", ""))
    row["html_url"] = f"https://github.com/{repository['full_name']}/issues/{number}"
    return 201, {}, row


def _comments(state, repository, number, method, body):
    place = {"repository": repository["id"], "number": number}
    if number not in [r["number"] for r in state["issues"][str(repository["id"])]]:
        return 404, {}, {"message": "Not Found"}
    if method == "GET":
        return 200, {}, [c for c in state["comments"] if place.items() <= c.items()]
    state["writes"] += 1
    url = f"https://github.com/{repository['full_name']}/issues/{number}#issuecomment-1"
    state["comments"].append({**place, "body": body["body"], "html_url": url})
    return 201, {}, state["comments"][-1]


# O que acontece do lado de fora.


def add_run(conclusion: str, name="Testes", repository=501) -> None:
    state = load()
    _run(state, repository, name, conclusion)
    save(state)


def add_issue(title: str, repository=501, **options) -> int:
    state = load()
    state["next"] += 1
    number = _open(state, repository, state["next"], title, **options)["number"]
    save(state)
    return number


def close(number: int, repository=501) -> None:
    state = load()
    for row in state["issues"][str(repository)]:
        if row["number"] == number:
            row["state"], row["updated_at"] = "closed", _stamp()
    save(state)


def fail(kind: str, method="GET") -> None:
    """A próxima chamada desse tipo falha: fora, ritmo, chave, perdido ou incerto."""
    state = load()
    state["faults"].append({"kind": kind, "method": method})
    save(state)


def change(**values) -> None:
    save(load() | values)
