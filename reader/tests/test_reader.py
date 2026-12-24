import http.client
import io
import json
import threading
from http.server import ThreadingHTTPServer

import pytest
from pypdf import PdfReader, PdfWriter

import server
from extract import Unreadable, extract
from tests.files import make_docx, make_pdf


def text(kind, data):
    return "\n".join(b["text"] for b in extract(kind, data)["blocks"])


def test_pdf_keeps_page_numbers_and_counts_pages_without_text():
    result = extract("pdf", make_pdf("Garantia de 12 meses", "", "Troca em até 7 dias"))
    assert (result["pages"], result["empty_pages"]) == (3, 1)
    assert [b["page"] for b in result["blocks"]] == [1, 3]
    assert "até 7 dias" in result["blocks"][1]["text"]


def test_docx_and_plain_text():
    assert (
        text("docx", make_docx("Prazo de entrega", "Cinco dias"))
        == "Prazo de entrega\n\nCinco dias"
    )
    assert text("txt", "Ação".encode("cp1252")) == "Ação"
    assert text("txt", "Ação".encode("utf-16")) == "Ação"
    assert text("md", b"\xef\xbb\xbf# T") == "# T"


def locked_pdf():
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf("Segredo"))))
    writer.encrypt("senha")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize(
    ("kind", "data", "reason"),
    [
        ("pdf", b"isto nao e pdf", "não é um PDF"),
        ("pdf", b"%PDF-1.4\nlixo", "danificado"),
        ("pdf", make_pdf(""), "OCR"),
        ("pdf", locked_pdf(), "senha"),
        ("docx", b"PK\x03\x04lixo", "Word"),
        ("docx", make_docx("x", prolog='<!DOCTYPE a [<!ENTITY b "c">]>'), "não permitida"),
        ("txt", b"MZ\x00\x00\x01", "não é um texto"),
        ("txt", b"  \n ", "Nenhum texto"),
    ],
)
def test_unreadable_files_explain_why(kind, data, reason):
    with pytest.raises(Unreadable, match=reason):
        extract(kind, data)


@pytest.fixture
def call():
    service = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=service.serve_forever, daemon=True).start()

    def send(path, body):
        connection = http.client.HTTPConnection("127.0.0.1", service.server_port, timeout=90)
        connection.request("POST", path, body)
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    yield send
    service.shutdown()


def test_service(call):
    status, body = call("/extract/pdf", make_pdf("Olá"))
    assert (status, body["blocks"][0]["text"].strip()) == (200, "Olá")
    assert call("/extract/pdf", b"nada")[0] == 422
    assert call("/extract/exe", b"nada")[0] == 404
    assert call("/embed", b'{"kind":"query","texts":["a"]}')[0] == 503  # sem modelo


def test_a_bomb_only_kills_its_own_process(call):
    bomb = make_docx("a" * 50_000_000)  # 50 MB de texto em poucos KB
    assert len(bomb) < 200_000
    status, body = call("/extract/docx", bomb)
    assert status == 422 and "demais" in body["error"]
    assert call("/extract/txt", b"continua de pe")[0] == 200
