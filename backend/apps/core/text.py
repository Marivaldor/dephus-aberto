"""Comparação simples de textos em português, sem IA."""

import re
import unicodedata

# Palavras comuns demais para ligar uma reunião a uma tarefa.
COMMON = set(
    "reuniao alinhamento semanal mensal diaria projeto sobre para com como mais cliente equipe "
    "time tarefa revisar fazer enviar verificar validar preparar definir hoje amanha".split()
)


def plain(text: str) -> str:
    """Minúsculas, sem acento."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def words(text: str) -> set[str]:
    """Palavras que ajudam a ligar dois textos pelo assunto."""
    return {w for w in re.findall(r"\w{4,}", plain(text)) if w not in COMMON}
