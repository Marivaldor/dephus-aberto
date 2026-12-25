from django.conf import settings
from django.http import JsonResponse


class PublicAddressMiddleware:
    """Com um proxy à frente, quem chega direto pela porta local traz menos endereços em
    X-Forwarded-For do que o esperado. Sem saber quem é o cliente, o limite de tentativas não vale:
    a entrada é recusada, com o endereço certo na mensagem."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        chain = request.headers.get("x-forwarded-for")
        entry = request.path.startswith(("/api/", "/_allauth/"))  # /healthz segue respondendo
        if entry and chain and len(chain.split(",")) < settings.ALLAUTH_TRUSTED_PROXY_COUNT:
            text = f"Este não é o endereço do Dephus. Abra {settings.PUBLIC_URL}"
            return JsonResponse({"detail": text}, status=403)
        return self.get_response(request)
