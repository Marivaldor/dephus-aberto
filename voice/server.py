"""Serviço interno do Dephus. Não tem segredos, banco nem saída para a internet.

POST /transcribe  bytes do áudio -> {"text", "seconds"}, 422 se não servir ou 503 se ocupado
GET  /healthz                    -> {"model"}

O áudio e o texto nunca são gravados nem registrados aqui.
"""

import json
import logging
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

from transcribe import MODEL_DIR

MAX_BODY = 10 * 1024**2
SECONDS = 150
WAIT = 20
SCRIPT = str(Path(__file__).with_name("transcribe.py"))

logger = logging.getLogger("voice")
working = Lock()  # um de cada vez: memória previsível


def ready() -> bool:
    return Path(MODEL_DIR, "model.bin").exists()


def transcribe(data: bytes) -> tuple[int, dict]:
    if not working.acquire(timeout=WAIT):
        return 503, {"error": "Outro áudio está sendo transcrito."}
    try:
        done = subprocess.run(  # noqa: S603 (comando fixo)
            [sys.executable, "-s", SCRIPT], input=data, capture_output=True, timeout=SECONDS
        )
    except subprocess.TimeoutExpired:
        return 422, {"error": "A transcrição demorou demais. Grave um trecho menor."}
    finally:
        working.release()
    if done.returncode:
        logger.warning("A transcrição terminou com código %s", done.returncode)
        return 422, {"error": "O áudio não pôde ser transcrito."}
    result = json.loads(done.stdout)
    return (422 if "error" in result else 200), result


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def do_GET(self):
        self.reply(200, {"model": ready()})

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if self.path != "/transcribe":
            return self.reply(404, {"error": "Não existe."})
        if not 0 < size <= MAX_BODY:
            return self.reply(413, {"error": "Tamanho não aceito."})
        if not ready():
            return self.reply(503, {"error": "O modelo de transcrição não está instalado."})
        return self.reply(*transcribe(self.rfile.read(size)))

    def reply(self, status: int, body: dict) -> None:
        content = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args):  # nunca registra o que foi dito
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    logger.info("Pronto. Modelo %s", "instalado" if ready() else "não instalado")
    ThreadingHTTPServer(("0.0.0.0", 8300), Handler).serve_forever()  # noqa: S104
