"""Conector com dados inventados. Nenhum nome, valor ou documento corresponde à loja real."""

from datetime import date
from decimal import Decimal

from apps.erp.contract import Customer, FiscalDocument, Order, Purchase, StockItem, Supplier


class FictitiousERP:
    name = "Dados fictícios"
    fictitious = True

    def customers(self):
        return [
            Customer("C-001", "Cliente Exemplo Um", "Recife"),
            Customer("C-002", "Cliente Exemplo Dois", "Anápolis"),
            Customer("C-003", "Escola Modelo", "Olinda"),
        ]

    def suppliers(self):
        return [
            Supplier("F-001", "Distribuidora Fictícia", "Informática"),
            Supplier("F-002", "Papéis de Teste", "Papelaria"),
        ]

    def stock(self):
        return [
            StockItem("CAB-01", "Cabo USB-C 1 m", 42, 10, Decimal("8.50"), Decimal("24.90")),
            StockItem("CAN-01", "Caneca personalizada", 6, 12, Decimal("11.00"), Decimal("39.90")),
            StockItem("CAD-01", "Caderno 96 folhas", 0, 15, Decimal("7.20"), Decimal("18.90")),
        ]

    def orders(self):
        return [
            Order("P-1001", "C-001", date(2026, 12, 18), "entregue", Decimal("64.80")),
            Order("P-1002", "C-003", date(2026, 12, 21), "em separação", Decimal("378.00")),
        ]

    def purchases(self):
        return [Purchase("O-201", "F-002", date(2026, 12, 29), "a caminho", Decimal("540.00"))]

    def fiscal_documents(self):
        return [FiscalDocument("000001", "NFC-e", "P-1001", date(2026, 12, 18), Decimal("64.80"))]
