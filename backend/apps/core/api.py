import time

from allauth.account.authentication import get_authentication_records
from allauth.mfa.utils import is_mfa_enabled
from django.conf import settings
from rest_framework import exceptions, permissions, views

from apps.core.db import activate_scope


def _mfa_records(request) -> list[dict]:
    records = get_authentication_records(request._request, request.user)
    return [r for r in records if r.get("method") == "mfa"]


class SecondFactorRequired(permissions.BasePermission):
    """Exige que esta sessão tenha passado pelo segundo fator."""

    message = "Configure ou confirme o segundo fator para continuar."
    code = "second_factor_required"

    def has_permission(self, request, view):
        return is_mfa_enabled(request.user, types=["totp"]) and (
            bool(_mfa_records(request)) or bool(request.session.get("mfa_enrolled"))
        )


class RecentSecondFactor(permissions.BasePermission):
    """Exige confirmação recente do segundo fator em alterações sensíveis."""

    message = "Confirme o código do aplicativo autenticador para continuar."
    code = "reauthentication_required"

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        limit = time.time() - settings.ACCOUNT_REAUTHENTICATION_TIMEOUT
        return any(r.get("reauthenticated") and r["at"] > limit for r in _mfa_records(request))


class ScopedAPIView(views.APIView):
    """Base de toda a API: sessão, segundo fator e escopo de dados no banco."""

    permission_classes = [permissions.IsAuthenticated, SecondFactorRequired]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        activate_scope(request.user.pk)


def exception_handler(exc, context):
    response = views.exception_handler(exc, context)
    if response is not None and isinstance(exc, exceptions.APIException):
        if isinstance(response.data, dict) and "detail" in response.data:
            response.data["code"] = exc.get_codes()
    return response
