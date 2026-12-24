"""Cliente do serviço `runner`, que roda scripts em WebAssembly, sem rede, arquivos ou segredos."""

import http.client
import json
from urllib.parse import urlsplit

from django.conf import settings

BAD_TEXT = "O resultado tem caracteres que não são aceitos."
TIMEOUT = 40  # a fila do executor atende um script por vez


class Unavailable(Exception):
    """O serviço não respondeu. Vale tentar mais tarde."""


def execute(script: str, entry: dict, data: dict) -> dict:
    """Devolve `ok`, `ms` e `output` ou `error`."""
    connection = http.client.HTTPConnection(urlsplit(settings.RUNNER_URL).netloc, timeout=TIMEOUT)
    body = json.dumps({"script": script, "input": entry, "data": data}).encode()
    try:
        connection.request("POST", "/run", body)
        response = connection.getresponse()
        result = json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
        raise Unavailable(str(exc)) from exc
    finally:
        connection.close()
    if response.status != 200:
        raise Unavailable(result.get("error", ""))
    return result if _storable(result) else {"ok": False, "ms": 0, "error": BAD_TEXT}


def _storable(result: dict) -> bool:
    """O banco não guarda o caractere nulo nem metades de emoji, que o script pode devolver."""
    try:
        text = json.dumps(result, ensure_ascii=False)
        text.encode()
    except ValueError:
        return False
    return "\\u0000" not in text
