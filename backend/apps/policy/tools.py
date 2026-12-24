"""Ferramentas que o portão pode executar. Cada módulo registra as suas ao iniciar."""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Tool:
    """`run` só pode alterar o banco: a ação e o registro de que ela ocorreu são confirmados
    na mesma transação, e é isso que garante uma única execução. Uma ferramenta com efeito
    externo (enviar, pagar, reiniciar) usa `external` e só grava o envio em uma fila, com estado
    "enviando" e um modo de saber se ele chegou antes de repetir. Exemplo: apps/github."""

    key: str
    label: str
    description: str
    run: Callable  # (context, arguments) -> texto do resultado
    destructive: bool = False  # sempre pergunta, com segundo fator recente
    external: bool = False  # sai do Dephus: sempre pergunta, e só no painel

    @property
    def always_asks(self) -> bool:
        return self.destructive or self.external


_tools: dict[str, Tool] = {}


def register(tool: Tool) -> None:
    _tools[tool.key] = tool


def get(key: str) -> Tool:
    return _tools[key]


def all_tools() -> list[Tool]:
    return sorted(_tools.values(), key=lambda tool: tool.key)
