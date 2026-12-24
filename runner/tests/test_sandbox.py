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


# Testes de um projeto


@pytest.fixture
def check(compiled):
    def execute(files, tests=None):
        request = {"files": files, "tests": tests or [n for n in files if "test_" in n]}
        assert server.valid_project(json.dumps(request).encode())
        return server.execute(compiled, json.dumps(request).encode(), "test")

    return execute


def outcomes(result):
    assert result["ok"], result
    return {row["name"].rpartition(".")[2]: row["outcome"] for row in result["output"]}


def test_project_tests_run_and_failures_are_explained(check):
    tests = """import unittest
from loja.frete import frete

class Frete(unittest.TestCase):
    def test_gratis(self):
        self.assertEqual(frete(100), 0)
    def test_pago(self):
        self.assertEqual(frete(10), 20)
    def test_erro(self):
        frete(None)
    @unittest.skip("depois")
    def test_pulado(self):
        pass
    def test_partes(self):
        for total in (10, 100):
            with self.subTest(total=total):
                self.assertEqual(frete(total), 20)

def test_solto():
    assert frete(200) == 0

def test_com_recurso(tmp_path):
    pass
"""
    files = {
        "loja/__init__.py": "",
        "loja/frete.py": "def frete(total):\n    return 0 if total > 100 else 20\n",
        "tests/test_frete.py": tests,
    }
    result = check(files)
    assert outcomes(result) == {
        "test_gratis": "falhou",
        "test_pago": "passou",
        "test_erro": "erro",
        "test_pulado": "pulado",
        "test_partes": "passou",
        "test_solto": "passou",
        "test_com_recurso": "nao_rodou",
    }
    failure = next(row for row in result["output"] if row["outcome"] == "falhou")
    assert "20 != 0" in failure["detail"]
    files["loja/frete.py"] = files["loja/frete.py"].replace(">", ">=")
    files["tests/test_frete.py"] = tests.replace("(10, 100)", "(10, 20)")
    fixed = check(files)
    assert "falhou" not in outcomes(fixed).values()


def test_missing_package_is_not_a_pass(check):
    result = check({"test_a.py": "import pytest\n\ndef test_x():\n    pass\n"})
    assert outcomes(result) == {"test_a": "nao_rodou"}
    assert "pytest" in result["output"][0]["detail"]
    broken = check({"loja/__init__.py": "", "test_a.py": "import loja.nada\n"})
    assert outcomes(broken) == {"test_a": "erro"}


@pytest.mark.parametrize(
    "code",
    [
        "open('/projeto/novo', 'w')",
        "open('/projeto/a.txt', 'a')",
        "os.remove('/projeto/a.txt')",
        "open('/projeto/../pedido').read()",
        "open('/etc/passwd').read()",
        "os.symlink('/etc/passwd', '/projeto/b')",
        "socket.create_connection(('127.0.0.1', 8200))",
    ],
)
def test_project_only_reads_its_own_folder(check, code):
    test = f"import os, socket\n\ndef test_x():\n    {code}\n"
    assert outcomes(check({"a.txt": "oi", "test_x.py": test})) == {"test_x": "erro"}
    reading = "def test_x():\n    assert open('/projeto/a.txt').read() == 'oi'\n"
    assert outcomes(check({"a.txt": "oi", "test_x.py": reading})) == {"test_x": "passou"}


def test_endless_test_is_stopped(check):
    result = check({"test_x.py": "def test_x():\n    while True: pass\n"})
    assert not result["ok"] and "limite de tempo" in result["error"]


@pytest.mark.parametrize("name", ["../a.py", "/etc/a.py", "a//b.py", "a\\b.py", "a/./b.py", ""])
def test_paths_outside_the_project_are_refused(name):
    assert not server.valid_project(json.dumps({"files": {name: ""}, "tests": []}).encode())
