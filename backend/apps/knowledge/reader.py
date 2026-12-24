"""Cliente do serviço `reader`, que lê arquivos e gera vetores isolado do banco e da internet."""

import http.client
import json
from urllib.parse import urlsplit

from django.conf import settings

EXTRACT_TIMEOUT = 150  # a fila do leitor atende um arquivo por vez
EMBED_TIMEOUT = 60
QUERY_TIMEOUT = 8


class Unavailable(Exception):
    """O serviço não respondeu ou está sem o modelo. Vale tentar mais tarde."""


class Unreadable(Exception):
    """O arquivo não pode ser lido. Tentar de novo não resolve."""


def _post(path: str, body: bytes, timeout: int) -> dict:
    connection = http.client.HTTPConnection(urlsplit(settings.READER_URL).netloc, timeout=timeout)
    try:
        connection.request("POST", path, body)
        response = connection.getresponse()
        result = json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise Unavailable(str(exc)) from exc
    finally:
        connection.close()
    if response.status == 422:
        raise Unreadable(result["error"])
    if response.status != 200:
        raise Unavailable(result.get("error", ""))
    return result


def extract(kind: str, data: bytes) -> dict:
    return _post(f"/extract/{kind}", data, EXTRACT_TIMEOUT)


def embed(kind: str, texts: list[str], timeout: int = EMBED_TIMEOUT) -> list[list[float]]:
    body = json.dumps({"kind": kind, "texts": texts}).encode()
    result = _post("/embed", body, timeout)
    if result["model"] != settings.EMBEDDING_MODEL:
        raise Unavailable("O leitor está com outro modelo de busca.")
    return result["vectors"]


def embed_query(text: str) -> list[float]:
    return embed("query", [text], QUERY_TIMEOUT)[0]
