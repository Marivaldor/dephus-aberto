"""Cliente do serviço `runner`, que roda scripts em WebAssembly, sem rede, arquivos ou segredos."""

import http.client
import json
from urllib.parse import urlsplit

from django.conf import settings

BAD_TEXT = "O resultado tem caracteres que não são aceitos."
TIMEOUT = 40  # a fila do executor atende um script por vez
TEST_TIMEOUT = 100


class Unavailable(Exception):
    """O serviço não respondeu. Vale tentar mais tarde."""


def execute(script: str, entry: dict, data: dict) -> dict:
    """Devolve `ok`, `ms` e `output` ou `error`."""
    return _ask("/run", {"script": script, "input": entry, "data": data}, TIMEOUT)


def test(files: dict[str, str], tests: list[str]) -> dict:
    """Roda os testes de um projeto. `output` traz uma linha por teste: name, outcome e detail."""
    result = _ask("/test", {"files": files, "tests": tests}, TEST_TIMEOUT)
    if result["ok"] and not isinstance(result.get("output"), list):
        return {"ok": False, "ms": 0, "error": BAD_TEXT}
    return result


def _ask(path: str, request: dict, timeout: int) -> dict:
    connection = http.client.HTTPConnection(urlsplit(settings.RUNNER_URL).netloc, timeout=timeout)
    body = json.dumps(request).encode()
    try:
        connection.request("POST", path, body)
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
