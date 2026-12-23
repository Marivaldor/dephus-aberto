"""Contrato de leitura do ERP da empresa, independente do sistema que estiver por trás.

O Dephus só conhece estes tipos. Um ERP real entra como um novo conector que os devolve, sem
mudança em telas ou agentes. O contrato é somente leitura: escrita dependerá do módulo de
aprovações (entrega 1.4).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class Customer:
    id: str
    name: str
    city: str


@dataclass(frozen=True)
class Supplier:
    id: str
    name: str
    category: str


@dataclass(frozen=True)
class StockItem:
    sku: str
    name: str
    quantity: int
    minimum: int
    unit_cost: Decimal
    price: Decimal


@dataclass(frozen=True)
class Order:
    id: str
    customer_id: str
    placed_on: date
    status: str
    total: Decimal


@dataclass(frozen=True)
class Purchase:
    id: str
    supplier_id: str
    expected_on: date
    status: str
    total: Decimal


@dataclass(frozen=True)
class FiscalDocument:
    number: str
    kind: str
    order_id: str
    issued_on: date
    total: Decimal


class ERPUnavailable(Exception):
    """O ERP não respondeu ou devolveu algo fora do contrato."""


class ERPConnector(Protocol):
    name: str
    fictitious: bool

    def customers(self) -> Sequence[Customer]: ...
    def suppliers(self) -> Sequence[Supplier]: ...
    def stock(self) -> Sequence[StockItem]: ...
    def orders(self) -> Sequence[Order]: ...
    def purchases(self) -> Sequence[Purchase]: ...
    def fiscal_documents(self) -> Sequence[FiscalDocument]: ...


RESOURCES = {
    "clientes": "customers",
    "fornecedores": "suppliers",
    "estoque": "stock",
    "pedidos": "orders",
    "compras": "purchases",
    "documentos-fiscais": "fiscal_documents",
}
