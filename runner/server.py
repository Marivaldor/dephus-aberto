"""Serviço interno do Dephus. Não tem segredos, banco nem saída para a internet.

POST /run      {"script", "input", "data"}  -> {"ok", "output" ou "error", "ms"}
POST /test     {"files", "tests"}            -> {"ok", "output" ou "error", "ms"}
GET  /healthz                                -> 200 quando o Python isolado está pronto
"""

import json
import logging
import os
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

MAX_BODY = 1024**2
MAX_PROJECT = 6 * 1024**2
RUN_SECONDS = 20
TEST_SECONDS = 60
SANDBOX = str(Path(__file__).with_name("sandbox.py"))
PYTHON_WASM = os.environ.get("PYTHON_WASM", "/python/python.wasm")
CLEAN_ENV = {"PYTHONDONTWRITEBYTECODE": "1"}

logger = logging.getLogger("runner")
running = Lock()  # um de cada vez: memória previsível


def _spawn(*arguments, timeout, **options) -> subprocess.CompletedProcess:
    command = [sys.executable, "-s", SANDBOX, *arguments]
    return subprocess.run(  # noqa: S603 (comando fixo, sem shell)
        command, capture_output=True, timeout=timeout, env=CLEAN_ENV, **options
    )


def prepare() -> str:
    """Compila o interpretador para este processador, em um processo que devolve a memória."""
    target = os.path.join(tempfile.mkdtemp(prefix="runner-"), "python.cwasm")
    _spawn("compile", PYTHON_WASM, target, timeout=300, check=True)
    probe = {"script": "def run(entrada, dados): return 1", "input": {}, "data": {}}
    result = execute(target, json.dumps(probe).encode())
    if not result["ok"]:  # melhor não subir do que recusar toda Skill em silêncio
        raise SystemExit(f"O isolamento não funciona neste servidor: {result['error']}")
    return target


def execute(compiled: str, request: bytes, mode: str = "run") -> dict:
    seconds = TEST_SECONDS if mode == "test" else RUN_SECONDS
    with running:
        try:
            done = _spawn(mode, compiled, timeout=seconds, input=request)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "A execução demorou demais.", "ms": seconds * 1000}
    if done.stderr:
        # Só a última linha do nosso processo. O que o script escreve não passa por aqui.
        reason = done.stderr.decode(errors="replace").strip().rpartition("\n")[2][:200]
        logger.warning("Execução interrompida (código %s): %s", done.returncode, reason)
    if done.returncode:
        return {"ok": False, "error": "O script foi interrompido pelo isolamento.", "ms": 0}
    return json.loads(done.stdout)


def valid(body: bytes) -> bool:
    try:
        request = json.loads(body)
    except ValueError:
        return False
    return (
        isinstance(request, dict)
        and request.keys() == {"script", "input", "data"}
        and isinstance(request["script"], str)
    )


def valid_project(body: bytes) -> bool:
    try:
        request = json.loads(body)
    except ValueError:
        return False
    if not isinstance(request, dict) or request.keys() != {"files", "tests"}:
        return False
    files, tests = request["files"], request["tests"]
    return (
        isinstance(files, dict)
        and all(isinstance(text, str) and _inside(name) for name, text in files.items())
        and isinstance(tests, list)
        and all(isinstance(name, str) and name in files for name in tests)
    )


def _inside(name: str) -> bool:
    parts = name.split("/")
    return "\0" not in name and "\\" not in name and not {"", ".", ".."} & set(parts)


ROUTES = {"/run": ("run", MAX_BODY, valid), "/test": ("test", MAX_PROJECT, valid_project)}


class Handler(BaseHTTPRequestHandler):
    compiled = ""
    timeout = 30

    def do_GET(self):
        self.reply(200, {"ready": True})

    def do_POST(self):
        if self.path not in ROUTES:
            return self.reply(400, {"error": "Pedido inválido."})
        mode, limit, check = ROUTES[self.path]
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= limit:
            return self.reply(413, {"error": "Tamanho não aceito."})
        body = self.rfile.read(size)
        if not check(body):
            return self.reply(400, {"error": "Pedido inválido."})
        return self.reply(200, execute(self.compiled, body, mode))

    def reply(self, status: int, body: dict) -> None:
        content = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args):  # nunca registra o que foi executado
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    Handler.compiled = prepare()
    logger.info("Pronto.")
    ThreadingHTTPServer(("0.0.0.0", 8200), Handler).serve_forever()  # noqa: S104
