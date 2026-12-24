"""Extrai o texto de um arquivo. Roda em um processo próprio, com limites de CPU e memória.

Entrada: os bytes na entrada padrão e o tipo no primeiro argumento. Saída: JSON.
O arquivo é tratado como hostil: nada nele é executado e nenhum link é aberto.
"""

import io
import json
import resource
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

MEMORY = 512 * 1024**2
CPU_SECONDS = 45
MAX_PAGES = 1000
MAX_CHARS = 2_000_000
MAX_XML = 60 * 1024**2
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class Unreadable(Exception):
    """O motivo é mostrado ao dono."""


def plain(data: bytes) -> list[dict]:
    if b"\0" in data[:4096] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise Unreadable("O conteúdo não é um texto.")
    encodings = ["utf-16"] if data.startswith((b"\xff\xfe", b"\xfe\xff")) else ["utf-8-sig"]
    for encoding in [*encodings, "cp1252"]:
        try:
            return [{"page": None, "text": data.decode(encoding)}]
        except UnicodeDecodeError:
            continue
    raise Unreadable("Não foi possível reconhecer a codificação do texto. Salve em UTF-8.")


def pdf(data: bytes) -> list[dict]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if b"%PDF-" not in data[:1024]:
        raise Unreadable("O arquivo não é um PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise Unreadable("O PDF está protegido por senha.")
        if len(reader.pages) > MAX_PAGES:
            raise Unreadable(f"O PDF passa de {MAX_PAGES} páginas.")
        return [
            {"page": number, "text": page.extract_text() or ""}
            for number, page in enumerate(reader.pages, 1)
        ]
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        raise Unreadable("O PDF está danificado ou usa um recurso não suportado.") from exc


def docx(data: bytes) -> list[dict]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_XML:
                raise Unreadable("O documento é grande demais.")
            xml = archive.read(info)
    except (zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError) as exc:
        raise Unreadable("O arquivo não é um documento do Word (.docx).") from exc
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise Unreadable("O documento tem uma estrutura não permitida.")
    try:
        root = ElementTree.fromstring(xml)  # noqa: S314 (sem DOCTYPE, em processo limitado)
    except ElementTree.ParseError as exc:
        raise Unreadable("O documento do Word está danificado.") from exc
    lines = []
    for paragraph in root.iter(f"{WORD}p"):
        pieces = []
        for node in paragraph.iter():
            if node.tag == f"{WORD}t":
                pieces.append(node.text or "")
            elif node.tag in (f"{WORD}tab", f"{WORD}br"):
                pieces.append(" ")
        lines.append("".join(pieces))
    return [{"page": None, "text": "\n\n".join(lines)}]


READERS = {"txt": plain, "md": plain, "csv": plain, "pdf": pdf, "docx": docx}


def extract(kind: str, data: bytes) -> dict:
    blocks = READERS[kind](data)
    for block in blocks:
        # O PostgreSQL não guarda o caractere nulo; metades soltas de UTF-16 quebram o JSON.
        text = block["text"].replace("\0", "")
        block["text"] = text.encode("utf-8", "ignore").decode()
    if sum(len(b["text"]) for b in blocks) > MAX_CHARS:
        raise Unreadable("O arquivo tem texto demais. Divida em partes menores.")
    empty = sum(not b["text"].strip() for b in blocks)
    if empty == len(blocks):
        raise Unreadable(
            "Nenhum texto encontrado. Se for uma digitalização, passe antes por um OCR."
        )
    pages = len(blocks) if kind == "pdf" else None
    return {
        "pages": pages,
        "empty_pages": empty if pages else 0,
        "blocks": [b for b in blocks if b["text"].strip()],
    }


def main() -> None:
    # Se a memória do contêiner acabar, cai esta leitura, e não o serviço.
    if (score := Path("/proc/self/oom_score_adj")).exists():
        score.write_text("1000")
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    try:
        result = extract(sys.argv[1], sys.stdin.buffer.read())
    except Unreadable as exc:
        result = {"error": str(exc)}
    except (MemoryError, RecursionError):
        result = {"error": "O arquivo é complexo demais para ser lido."}
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
