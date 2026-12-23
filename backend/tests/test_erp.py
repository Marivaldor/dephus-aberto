"""Contrato do ERP. Todo conector novo entra na lista CONNECTORS e precisa passar aqui."""

from dataclasses import fields

import pytest

from apps.erp import contract, views
from apps.erp.fictitious import FictitiousERP

CONNECTORS = [FictitiousERP()]


@pytest.mark.parametrize("erp", CONNECTORS, ids=lambda e: e.name)
def test_connector_follows_the_contract(erp):
    for method in contract.RESOURCES.values():
        for row in getattr(erp, method)():
            for field in fields(row):
                assert isinstance(getattr(row, field.name), field.type), (method, field.name)


@pytest.mark.parametrize("erp", CONNECTORS, ids=lambda e: e.name)
def test_references_exist(erp):
    assert {o.customer_id for o in erp.orders()} <= {c.id for c in erp.customers()}
    assert {p.supplier_id for p in erp.purchases()} <= {s.id for s in erp.suppliers()}
    assert {d.order_id for d in erp.fiscal_documents()} <= {o.id for o in erp.orders()}


def test_api_marks_fictitious_data_and_reports_outage(signed_in, monkeypatch):
    body = signed_in.get("/api/v1/empresa/estoque").json()
    assert body["fictitious"] is True and len(body["rows"]) == 3
    assert signed_in.get("/api/v1/empresa/senhas").status_code == 404

    class Offline(FictitiousERP):
        def stock(self):
            raise contract.ERPUnavailable

    monkeypatch.setattr(views, "connector", Offline)
    assert signed_in.get("/api/v1/empresa/estoque").status_code == 503
