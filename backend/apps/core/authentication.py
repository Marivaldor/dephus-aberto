from allauth.headless.contrib.rest_framework.authentication import XSessionTokenAuthentication
from rest_framework import authentication


class SessionAuthentication(authentication.SessionAuthentication):
    def authenticate_header(self, request):
        return "Session"  # faz a API responder 401, e não 403, sem sessão


class AppAuthentication(XSessionTokenAuthentication):
    """O aplicativo manda o código da sessão em um cabeçalho, e não em cookie. É a mesma sessão
    da web: aparece em Sessões, exige segundo fator e pode ser encerrada de lá."""

    def authenticate(self, request):
        found = super().authenticate(request)
        if found:
            # As permissões e a auditoria leem a sessão da requisição original.
            request._request.session = found[1]
        return found
