"""Serviço interno do Dephus. Não tem segredos, banco nem saída para a internet.

POST /extract/<tipo>  bytes do arquivo      -> {"pages", "empty_pages", "blocks"} ou 422
POST /embed           {"kind", "texts"}     -> {"model", "vectors"} ou 503 sem o modelo
GET  /healthz                                -> {"model"}
"""

import json
import logging
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

import embed
from extract import READERS

MAX_BODY = 11 * 1024**2
MAX_TEXTS = 32
EXTRACT_SECONDS = 60
EXTRACTOR = str(Path(__file__).with_name("extract.py"))
TOO_COMPLEX = {"error": "O arquivo demorou demais ou é complexo demais para ser lido."}

logger = logging.getLogger("reader")
extracting, embedding = Lock(), Lock()  # um de cada vez: memória previsível


def extract(kind: str, data: bytes) -> tuple[int, dict]:
    with extracting:
        try:
            done = subprocess.run(  # noqa: S603 (comando fixo; `kind` vem de lista fechada)
                [sys.executable, "-s", EXTRACTOR, kind],
                input=data,
                capture_output=True,
                timeout=EXTRACT_SECONDS,
                env={"PYTHONDONTWRITEBYTECODE": "1"},
            )
        except subprocess.TimeoutExpired:
            return 422, TOO_COMPLEX
    if done.returncode:
        logger.warning("A leitura terminou com código %s", done.returncode)
        return 422, TOO_COMPLEX
    result = json.loads(done.stdout)
    return (422 if "error" in result else 200), result


class Handler(BaseHTTPRequestHandler):
    embedder: embed.Embedder | None = None
    timeout = 30

    def do_GET(self):
        self.reply(200, {"model": embed.NAME if self.embedder else None})

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= MAX_BODY:
            return self.reply(413, {"error": "Tamanho não aceito."})
        body = self.rfile.read(size)
        action, _, kind = self.path.strip("/").partition("/")
        if action == "extract" and kind in READERS:
            return self.reply(*extract(kind, body))
        if action == "embed":
            return self.reply(*self.embed(body))
        return self.reply(404, {"error": "Não existe."})

    def embed(self, body: bytes) -> tuple[int, dict]:
        if self.embedder is None:
            return 503, {"error": "O modelo de busca não está instalado."}
        data = json.loads(body)
        kind, texts = data["kind"], data["texts"]
        if kind not in embed.PREFIXES or not 0 < len(texts) <= MAX_TEXTS:
            return 400, {"error": "Pedido inválido."}
        with embedding:
            return 200, {"model": embed.NAME, "vectors": self.embedder(kind, texts)}

    def reply(self, status: int, body: dict) -> None:
        content = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args):  # nunca registra o que foi lido
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    Handler.embedder = embed.load()
    logger.info("Pronto. Modelo: %s", embed.NAME if Handler.embedder else "não instalado")
    ThreadingHTTPServer(("0.0.0.0", 8100), Handler).serve_forever()  # noqa: S104
