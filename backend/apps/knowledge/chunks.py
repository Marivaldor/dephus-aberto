"""Divide o texto em trechos que cabem no modelo de busca, sem perder página nem seção."""

import re
from dataclasses import dataclass

SIZE = 1000
OVERLAP = 150


@dataclass
class Piece:
    text: str
    page: int | None
    heading: str


def _sentences(paragraph: str) -> list[str]:
    """Quebra um parágrafo longo em frases e, em último caso, em espaços."""
    parts = []
    for sentence in re.split(r"(?<=[.!?;:])\s+", paragraph):
        while len(sentence) > SIZE:
            cut = sentence.rfind(" ", SIZE // 2, SIZE)
            cut = cut if cut > 0 else SIZE
            parts.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        parts.append(sentence)
    return [p for p in parts if p]


def _tail(text: str) -> str:
    """Final do trecho anterior, a partir de uma palavra inteira, para não cortar uma ideia."""
    if len(text) <= OVERLAP:
        return ""
    return text[-OVERLAP:].partition(" ")[2]


class _Builder:
    """Junta parágrafos até o limite e fecha um trecho a cada página ou título."""

    def __init__(self):
        self.pieces: list[Piece] = []
        self.heading = ""
        self.page: int | None = None
        self.current = ""
        self.fresh = False  # há texto novo além da sobreposição?

    def close(self) -> None:
        if self.fresh:
            self.pieces.append(Piece(self.current.strip(), self.page, self.heading[:200]))
        self.current, self.fresh = "", False

    def add(self, part: str) -> None:
        if self.fresh and len(self.current) + len(part) + 2 > SIZE:
            tail = _tail(self.current)
            self.close()
            self.current = tail if len(tail) + len(part) + 2 <= SIZE else ""
        self.current = f"{self.current}\n\n{part}" if self.current else part
        self.fresh = True


def split(blocks: list[dict], markdown: bool = False) -> list[Piece]:
    builder = _Builder()
    for block in blocks:
        builder.page = block["page"]
        for paragraph in re.split(r"\n\s*\n", block["text"]):
            paragraph = re.sub(r"[ \t]+", " ", paragraph).strip()
            title = markdown and re.match(r"#{1,6} +(.+)", paragraph)
            if title:
                builder.close()
                builder.heading = title.group(1).strip(" #")
            for part in [paragraph] if len(paragraph) <= SIZE else _sentences(paragraph):
                if part:
                    builder.add(part)
        builder.close()
    return builder.pieces
