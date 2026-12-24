"""Roda com o interpretador real: `python download_python.py <pasta>` e PYTHON_WASM definido."""

import json
import os

import pytest

import server

MARK = "segredo-do-servidor"


@pytest.fixture(scope="session")
def compiled():
    os.environ["SEGREDO"] = MARK
    return server.prepare()


@pytest.fixture
def run(compiled):
    def execute(script, entry=None, data=None):
        request = {"script": script, "input": entry or {}, "data": data or {}}
        return server.execute(compiled, json.dumps(request).encode())

    return execute


def body(code):
    return "def run(entrada, dados):\n    " + code.replace("\n", "\n    ")


def test_script_receives_input_and_returns_typed_output(run):
    result = run(
        body("return {'preco': entrada['custo'] * 2, 'n': len(dados['tarefas']), 't': 'ação'}"),
        {"custo": 12.5},
        {"tarefas": [1, 2]},
    )
    assert result["ok"] and result["output"] == {"preco": 25.0, "n": 2, "t": "ação"}


def test_standard_library_is_available(run):
    code = "import csv, datetime, decimal, re, statistics\nreturn statistics.mean([1, 2, 3])"
    assert run(body(code))["output"] == 2


@pytest.mark.parametrize(
    "code",
    [
        "return open('/etc/passwd').read()",
        "return open('/proc/self/environ').read()",
        "import os\nreturn os.listdir('/')",
        "return open('/tmp/x', 'w').write('x')",
        "return open('/app/server.py').read()",
        "import socket\nreturn socket.create_connection(('127.0.0.1', 8200))",
        "import urllib.request\nreturn urllib.request.urlopen('http://backend:8000/readyz').status",
        "import subprocess\nreturn subprocess.run(['id'], capture_output=True).returncode",
        "import os\nreturn os.system('id')",
        "import os\nreturn os.fork()",
        "import ctypes\nreturn ctypes.CDLL(None).getpid()",
    ],
)
def test_there_is_no_way_out(run, code):
    result = run(body(code))
    assert not result["ok"], result


def test_server_environment_is_not_visible(run):
    result = run(body("import os\nreturn dict(os.environ)"))
    assert result["ok"] and MARK not in json.dumps(result)


def test_runs_do_not_share_anything(run):
    run("import builtins\nbuiltins.marca = 1\n" + body("return 1"))
    result = run(body("import builtins\nreturn hasattr(builtins, 'marca')"))
    assert result["output"] is False


@pytest.mark.parametrize(
    "code, message",
    [
        ("while True: pass", "tempo de cálculo"),
        ("return len('a' * 400 * 2**20)", "memória"),
        ("return 'a' * 300_000", "grande demais"),
        ("return {1, 2}", "TypeError"),
        ("return float('nan')", "ValueError"),
        ("raise ValueError('valor negativo')", "valor negativo (linha 2)"),
        ("import os\nos._exit(0)", "sem devolver"),
        ("import sys\nsys.exit(3)", "SystemExit"),
        ("def f(): return f()\nreturn f()", "RecursionError"),
        ("import time\ntime.sleep(60)", "demorou demais"),
    ],
)
def test_limits_and_errors_are_explained(run, code, message):
    result = run(body(code))
    assert not result["ok"] and message in result["error"], result


def test_flooding_the_output_is_contained(run):
    code = "import sys\nfor _ in range(10**6): sys.__stdout__.write('x' * 1000)"
    assert not run(body(code))["ok"]
    assert run(body("return 1"))["ok"]


def test_missing_function_and_forged_answer(run):
    assert "run(entrada, dados)" in run("x = 1")["error"]
    code = "import sys, os\nsys.__stdout__.write('[1]')\nsys.__stdout__.flush()\nos._exit(0)"
    assert not run(body(code))["ok"]


@pytest.mark.parametrize("sent", [b"x", b"[]", b'{"script": 1, "input": {}, "data": {}}', b"{}"])
def test_invalid_requests_are_refused(sent):
    assert not server.valid(sent)
