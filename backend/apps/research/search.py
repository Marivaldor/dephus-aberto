"""Busca na internet. O contrato é pequeno para que outro serviço possa substituir a Tavily.

A página é lida pelo serviço de busca, e não pelo Dephus: nenhum endereço vindo de fora é aberto
a partir deste servidor."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from django.conf import settings

from apps.ai.catalog import SEARCH
from apps.ai.models import ProviderCredential
from apps.core.crypto import decrypt
from apps.core.db import data_scope

URL = "https://api.tavily.com"
RESULTS = 5
MAX_TEXT = 12_000
MAX_BODY = 8 * 1024**2
TIMEOUT = 45


class Failure(Exception):
    """`kind`: "chave", "limite", "ocupado" ou "falha". O texto pode ser mostrado ao dono."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class Page:
    url: str
    title: str
    text: str
    published: str = ""


@dataclass(frozen=True)
class Client:
    external: bool
    find: Callable[[str, list[str]], tuple[list[Page], int]]
    open: Callable[[list[str]], tuple[list[Page], int]]


def client(owner_id) -> Client | None:
    """Devolve None se não houver serviço de busca configurado."""
    with data_scope(owner_id):
        credential = ProviderCredential.objects.filter(provider=SEARCH.provider).first()
    if credential:
        key = decrypt(credential.api_key)
        return Client(
            True,
            lambda query, domains: _find(key, query, domains),
            lambda links: _open(key, links),
        )
    if settings.AI_SIMULATED:
        from apps.research import simulated

        return Client(False, simulated.find, simulated.open_links)
    return None


def _find(key: str, query: str, domains: list[str]) -> tuple[list[Page], int]:
    # https://docs.tavily.com/documentation/api-reference/endpoint/search
    body = {
        "query": query,
        "search_depth": "basic",
        "max_results": RESULTS,
        "include_raw_content": "text",
        "include_published_date": True,
        "include_usage": True,
    }
    if domains:
        body["include_domains"] = domains
    return _pages(_post(key, "/search", body))


def _open(key: str, links: list[str]) -> tuple[list[Page], int]:
    # https://docs.tavily.com/documentation/api-reference/endpoint/extract
    body = {"urls": links, "extract_depth": "basic", "format": "text", "include_usage": True}
    return _pages(_post(key, "/extract", body))


def _post(key: str, path: str, body: dict) -> dict:
    address = urlsplit(URL)
    kind = HTTPSConnection if address.scheme == "https" else HTTPConnection
    connection = kind(address.netloc, timeout=TIMEOUT)
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    try:
        connection.request("POST", path, json.dumps(body).encode(), headers)
        response = connection.getresponse()  # não segue redirecionamentos
        content = response.read(MAX_BODY + 1)
    except (OSError, HTTPException) as exc:
        raise Failure("ocupado", "O serviço de busca não respondeu.") from exc
    finally:
        connection.close()
    if len(content) > MAX_BODY:
        raise Failure("falha", "A busca devolveu conteúdo demais.")
    match response.status:
        case 200:
            pass
        case 401 | 403:
            raise Failure("chave", "O serviço de busca recusou a chave. Confira em IA e custos.")
        case 432 | 433:
            raise Failure("limite", "O limite de buscas contratado na Tavily acabou.")
        case 429 | 434 | 500 | 502 | 503 | 504:
            raise Failure("ocupado", "O serviço de busca está ocupado.")
        case _:
            raise Failure("falha", "O serviço de busca recusou o pedido.")
    try:
        data = json.loads(content)
    except ValueError as exc:
        raise Failure("falha", "O serviço de busca devolveu uma resposta inválida.") from exc
    if not isinstance(data, dict):
        raise Failure("falha", "O serviço de busca devolveu uma resposta inválida.")
    return data


def _pages(data: dict) -> tuple[list[Page], int]:
    pages = []
    for item in data.get("results") or []:
        url = str(item.get("url") or "")
        if urlsplit(url).scheme not in ("http", "https") or len(url) > 2000:
            continue
        text = str(item.get("raw_content") or item.get("content") or "")
        pages.append(
            Page(
                url=url,
                title=_clean(item.get("title"), 300),
                text=text.replace("\0", "")[:MAX_TEXT],
                published=_clean(item.get("published_date"), 40),
            )
        )
    usage = data.get("usage")
    credits = usage.get("credits") if isinstance(usage, dict) else None
    return pages, credits if isinstance(credits, int) and credits >= 0 else 1


def _clean(value, limit: int) -> str:
    return " ".join(str(value or "").replace("\0", "").split())[:limit]
