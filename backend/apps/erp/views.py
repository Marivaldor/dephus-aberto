from dataclasses import asdict

from django.shortcuts import get_object_or_404
from rest_framework import exceptions
from rest_framework.response import Response

from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.erp.contract import RESOURCES, ERPConnector, ERPUnavailable
from apps.erp.fictitious import FictitiousERP


def connector() -> ERPConnector:
    """Ponto único de troca quando houver um conector real."""
    return FictitiousERP()


class ERPOffline(exceptions.APIException):
    status_code = 503
    default_detail = "O ERP não respondeu. Tente de novo em alguns minutos."
    default_code = "erp_unavailable"


class ERPView(ScopedAPIView):
    def get(self, request, resource):
        if resource not in RESOURCES:
            raise exceptions.NotFound()
        get_object_or_404(Context, slug="empresa")
        erp = connector()
        try:
            rows = getattr(erp, RESOURCES[resource])()
        except ERPUnavailable as exc:
            raise ERPOffline() from exc
        return Response(
            {"source": erp.name, "fictitious": erp.fictitious, "rows": [asdict(r) for r in rows]}
        )
