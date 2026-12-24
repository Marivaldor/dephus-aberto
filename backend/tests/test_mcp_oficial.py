"""O cliente contra o servidor do pacote oficial do MCP, por HTTP de verdade, em 127.0.0.1.

O servidor fictício foi escrito por quem escreveu o cliente. Este não."""

import threading
import time
from typing import Annotated

import pytest
import uvicorn
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from apps.mcp import content
from apps.mcp.client import MODERN, Client, Failure

SEEN = []


def build() -> MCPServer:
    server = MCPServer("Loja de teste")

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True), title="Somar")
    def somar(a: int, b: int) -> int:
        """Soma dois números."""
        return a + b

    @server.tool()
    def registrar(
        texto: str,
        regiao: Annotated[str, Field(json_schema_extra={"x-mcp-header": "Regiao"})],
    ) -> str:
        """Registra um texto."""
        SEEN.append((texto, regiao))
        return f"Registrado: {texto}"

    @server.tool()
    def falhar() -> str:
        """Sempre falha."""
        raise ValueError("motivo interno")

    return server


@pytest.fixture(scope="module")
def ports():
    running = []
    for as_json in (False, True):
        app = build().streamable_http_app(json_response=as_json)
        config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error")
        server = uvicorn.Server(config)
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.02)
        running.append((server, server.servers[0].sockets[0].getsockname()[1]))
    yield [port for _, port in running]
    for server, _ in running:
        server.should_exit = True


@pytest.fixture(params=["eventos", "json"])
def url(request, ports, settings):
    port = ports[request.param == "json"]
    settings.AI_SIMULATED = False
    settings.MCP_PRIVATE_HOSTS = [f"127.0.0.1:{port}"]
    SEEN.clear()
    return f"http://127.0.0.1:{port}/mcp"


@pytest.fixture(params=["atual", "antiga"])
def api(request, url):
    with Client(url, "") as found:
        if request.param == "atual":
            found.discover()
            assert found.version == MODERN and not found._session
        else:
            found._start()
            assert found.version == "2025-11-25"
        yield found


def test_official_server_lists_and_runs_tools(api):
    rows, cut = api.tools()
    tools = {row["name"]: content.review(row) for row in rows}
    assert not cut and set(tools) == {"somar", "registrar", "falhar"}
    assert tools["somar"]["read_only"] and not tools["registrar"]["read_only"]
    assert not any(tool["problem"] for tool in tools.values())

    answer = api.call("somar", {"a": 2, "b": 3}, tools["somar"]["schema"])
    assert content.result(answer) == ("5", False)

    # Acento, espaço e quebra de linha vão codificados no cabeçalho, e o servidor confere.
    given = {"texto": "pão", "regiao": " São Paulo\ncentro"}
    answer = api.call("registrar", given, tools["registrar"]["schema"])
    assert content.result(answer) == ("Registrado: pão", False)
    assert SEEN == [("pão", " São Paulo\ncentro")]

    assert content.result(api.call("falhar", {}, tools["falhar"]["schema"]))[1]


def test_official_server_refuses_what_is_wrong(url):
    with Client(url, "") as api:
        api.discover()
        assert content.result(api.call("nao_existe", {}, {"type": "object"}))[1]
        # Esquema guardado sem a marca do cabeçalho: o servidor pede para ler a lista de novo.
        with pytest.raises(Failure) as exc:
            api.call("registrar", {"texto": "x", "regiao": "y"}, {"type": "object"})
        assert exc.value.kind == "versao" and SEEN == []
