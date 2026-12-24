"""Lê uma transcrição em texto, WebVTT ou SRT e a divide em falas. Não interpreta marcação."""

import re

KINDS = ("txt", "md", "vtt", "srt")
MAX_BYTES = 2 * 1024**2
MAX_CHARS = 400_000  # algumas horas de conversa
MAX_LINE = 1000

_TIMING = re.compile(r"^((?:\d{1,3}:)?\d{1,2}:\d{2})[.,]\d{1,3} --> ")
_VOICE = re.compile(r"^<v(?:\.[\w.]+)? ([^<>]{1,80})>")
_TAG = re.compile(r"<[^<>]{0,100}>")
_CLOCK = r"(?:\d{1,3}:)?\d{1,2}:\d{2}"
# "[00:12] Ana: fala", "Ana (00:12): fala" e "Ana: fala"
_SPOKEN = re.compile(
    rf"^(?:\[?({_CLOCK})\]?\s+)?([^\W\d][^:\[\]()<>]{{0,60}}?)\s*(?:[\[(]({_CLOCK})[\])])?:\s+(\S.*)$"
)
# Cabeçalho em uma linha só, como o Teams copia: "Ana Souza   0:12"
_HEADER = re.compile(rf"^([^\W\d][^:\[\]()<>]{{0,60}}?)\s{{1,20}}({_CLOCK})$")


class Unreadable(Exception):
    """O motivo é mostrado ao dono."""


def decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _pieces(text: str) -> list[str]:
    """Fala longa demais vira várias, cortadas em um espaço."""
    pieces = []
    while len(text) > MAX_LINE:
        cut = text.rfind(" ", 1, MAX_LINE) if " " in text[1:MAX_LINE] else MAX_LINE
        pieces.append(text[:cut].strip())
        text = text[cut:].strip()
    return [*pieces, text]


def parse(text: str) -> list[dict]:
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text.replace("\r\n", "\n").replace("\r", "\n"))
    if len(text) > MAX_CHARS:
        raise Unreadable(f"A transcrição passa de {MAX_CHARS} letras. Divida em duas reuniões.")
    rows = [row.strip() for row in text.split("\n")]
    captions = any(_TIMING.match(row) for row in rows)
    found: list[dict] = []
    speaker = time = ""
    skipping = captions  # em legendas, só interessa o que vem depois de uma marca de tempo
    for row in rows:
        if not row:
            skipping = captions
            continue
        if timing := _TIMING.match(row):
            time, skipping = timing[1], False
            if captions:
                speaker = ""
            continue
        if skipping:
            continue
        if voice := _VOICE.match(row):
            speaker = voice[1].strip()
        if captions:
            row = _TAG.sub("", row).strip()
        if header := not captions and _HEADER.match(row):
            speaker, time = header[1].strip(), header[2]
            continue
        if spoken := _SPOKEN.match(row):
            speaker, time = spoken[2].strip(), spoken[1] or spoken[3] or (time if captions else "")
            row = spoken[4]
        if not row:
            continue
        last = found[-1] if found else None
        same = last and last["speaker"] == speaker and len(last["text"]) + len(row) < 300
        # Legenda corta uma frase em várias marcas. Juntar devolve a frase inteira.
        if captions and same and not re.search(r"[.!?…]$", last["text"]):
            last["text"] += f" {row}"
            continue
        found += [{"speaker": speaker, "time": time, "text": piece} for piece in _pieces(row)]
    if not found:
        raise Unreadable("Não há nenhuma fala neste texto.")
    return found


def speakers(lines: list[dict]) -> list[str]:
    return list(dict.fromkeys(line["speaker"] for line in lines if line["speaker"]))
