"""Uso do plano do ChatGPT pelo login oficial da OpenAI (Sign in with ChatGPT).

Referência: https://developers.openai.com/siwc/token-sharing-open-source
O login acontece no computador do dono, com `web/public/conectar_chatgpt.py`, porque a OpenAI só
devolve o resultado para 127.0.0.1. Depois, só este servidor renova os tokens.
"""

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from django.conf import settings
from django.utils import timezone

from apps.ai.errors import AIError
from apps.ai.models import ChatGPTConnection
from apps.core.crypto import decrypt, encrypt
from apps.core.db import data_scope

logger = logging.getLogger(__name__)

SLUG = "chatgpt"
ISSUER = "https://auth.openai.com"
DISCOVERY_URL = f"{ISSUER}/.well-known/openid-configuration"
TOKEN_URL = f"{ISSUER}/api/accounts/oauth/token"
API_URL = "https://api.openai.com/v1"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
TIMEOUT = 20
MARGIN = timedelta(minutes=5)
# O dono só autoriza o uso nas conversas que ele mesmo inicia. Tarefas de fundo ficam de fora:
# os termos da OpenAI exigem consentimento expresso para elas.
ALLOWED_TASKS = {("assistente", "chat")}
# Erros que encerram a conexão. Os demais são passageiros e mantêm os tokens.
TERMINAL = {
    "invalid_grant",
    "invalid_refresh_token",
    "token_expired",
    "refresh_token_expired",
    "refresh_token_invalidated",
    "refresh_token_reused",
}


class ProviderError(Exception):
    def __init__(self, status: int, code: str = ""):
        super().__init__(f"{status} {code}")
        self.status = status
        self.code = code


@dataclass
class Access:
    token: str
    model: str


def enabled() -> bool:
    return settings.CHATGPT_PLAN


def _call(url: str, form: dict | None = None, token: str = "") -> dict:
    request = urllib.request.Request(  # noqa: S310  endereços fixos ou da descoberta oficial
        url, data=urllib.parse.urlencode(form).encode() if form else None
    )
    request.add_header("Accept", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ProviderError(exc.code, _error_code(exc.read())) from None
    except OSError:
        raise ProviderError(0, "sem_conexao") from None
    try:
        return json.loads(body) if body else {}
    except ValueError:
        raise ProviderError(0, "resposta_invalida") from None


def _error_code(body: bytes) -> str:
    try:
        error = json.loads(body).get("error", "")
    except (ValueError, AttributeError):
        return ""
    return str(error.get("code") or "" if isinstance(error, dict) else error)[:60]


def _verify(id_token: str, client_id: str, nonce: str) -> dict:
    try:
        keys = jwt.PyJWKClient(_call(DISCOVERY_URL)["jwks_uri"], timeout=TIMEOUT)
        claims = jwt.decode(
            id_token,
            keys.get_signing_key_from_jwt(id_token).key,
            algorithms=["RS256", "ES256"],
            audience=client_id,
            issuer=ISSUER,
            leeway=60,
            options={"require": ["exp", "iat", "sub", "nonce"]},
        )
    except (jwt.PyJWKClientConnectionError, ProviderError):
        raise AIError("chatgpt_offline", "Não foi possível falar com a OpenAI agora.") from None
    except (jwt.PyJWTError, KeyError):
        raise AIError(
            "chatgpt_invalid", "O login não foi reconhecido pela OpenAI ou já venceu. Refaça-o."
        ) from None
    if claims["nonce"] != nonce:
        raise AIError("chatgpt_invalid", "O arquivo não corresponde a este login. Refaça-o.")
    return claims


def get_connection(owner_id) -> ChatGPTConnection:
    """O identificador deste servidor nasce antes do primeiro login e nunca muda."""
    return ChatGPTConnection.objects.get_or_create(
        owner_id=owner_id, defaults={"host_id": f"urn:uuid:{uuid.uuid4()}"}
    )[0]


def _store(connection: ChatGPTConnection, data: dict) -> None:
    connection.access_token = encrypt(data["access_token"])
    if data.get("refresh_token"):
        connection.refresh_token = encrypt(data["refresh_token"])
    connection.expires_at = timezone.now() + timedelta(seconds=int(data.get("expires_in", 3600)))


def _clear(connection: ChatGPTConnection) -> None:
    connection.access_token = connection.refresh_token = ""
    connection.expires_at = None


def _available(token: str) -> list[dict]:
    found = _call(f"{API_URL}/models", token=token).get("models", [])
    return [
        {"slug": m["slug"], "label": m.get("display_name") or m["slug"]}
        for m in found
        if m.get("visibility") == "list"
    ]


def connect(connection: ChatGPTConnection, data: dict) -> None:
    """Recebe o login feito no computador do dono e confere tudo antes de guardar."""
    if data["host_id"] != connection.host_id:
        raise AIError("chatgpt_invalid", "O arquivo foi gerado para outro servidor.")
    if connection.client_id and data["client_id"] != connection.client_id:
        raise AIError("chatgpt_invalid", "O arquivo é de outro registro. Use o comando da tela.")
    if PLAN_SCOPE not in data["scope"].split():
        raise AIError("chatgpt_scope", "A OpenAI não liberou o uso do plano neste login.")
    claims = _verify(data["id_token"], data["client_id"], data["nonce"])
    if connection.subject and claims["sub"] != connection.subject:
        raise AIError("chatgpt_invalid", "O login é de outra conta do ChatGPT.")
    # A partir daqui quem renova é o servidor.
    connection.client_id = data["client_id"]
    connection.subject = claims["sub"]
    connection.email = claims.get("email", "")
    _store(connection, data)
    # A validade conta desde o login, que pode ter sido minutos antes da importação.
    issued = datetime.fromtimestamp(claims["iat"], UTC)
    connection.expires_at = min(
        connection.expires_at, issued + timedelta(seconds=data["expires_in"])
    )
    update_models(connection)


def update_models(connection: ChatGPTConnection) -> None:
    try:
        connection.available_models = _available(decrypt(connection.access_token))
    except ProviderError as exc:
        raise AIError("chatgpt_models", _explain(exc)) from None
    slugs = [m["slug"] for m in connection.available_models]
    if connection.model not in slugs:
        connection.model = slugs[0] if slugs else ""


def _refresh(connection: ChatGPTConnection) -> None:
    data = _call(
        TOKEN_URL,
        {
            "grant_type": "refresh_token",
            "client_id": connection.client_id,
            "refresh_token": decrypt(connection.refresh_token),
            "resource": API_URL,
        },
    )
    _store(connection, data)
    connection.save()


def ensure_fresh(owner_id) -> ChatGPTConnection:
    """Renova o token se preciso. A trava na linha impede duas renovações ao mesmo tempo."""
    failure = None
    with data_scope(owner_id):
        connection = ChatGPTConnection.objects.select_for_update().filter(owner_id=owner_id).first()
        if not enabled() or connection is None or not connection.refresh_token:
            raise AIError("no_credential", "Falta conectar o ChatGPT na tela de IA e custos.")
        if connection.expires_at - MARGIN < timezone.now():
            try:
                _refresh(connection)
            except ProviderError as exc:
                failure = exc
                if exc.code in TERMINAL:
                    _clear(connection)
                    connection.save()
    # Fora do bloco: a exceção não pode desfazer a gravação da conexão encerrada.
    if failure:
        logger.warning("Renovação do ChatGPT falhou: %s", failure)
        raise AIError("chatgpt_refresh", _explain(failure))
    return connection


def access(owner_id) -> Access:
    connection = ensure_fresh(owner_id)
    if not connection.model:
        raise AIError("no_model", "Escolha um modelo do plano na tela de IA e custos.")
    return Access(decrypt(connection.access_token), connection.model)


def disconnect(connection: ChatGPTConnection) -> bool:
    """Revoga na OpenAI e apaga os tokens. Devolve se a revogação foi confirmada."""
    confirmed = True
    if connection.refresh_token:
        try:
            _call(
                _call(DISCOVERY_URL)["revocation_endpoint"],
                {
                    "token": decrypt(connection.refresh_token),
                    "token_type_hint": "refresh_token",
                    "client_id": connection.client_id,
                },
            )
        except (ProviderError, KeyError):
            confirmed = False
    _clear(connection)
    connection.save()
    return confirmed


def _explain(exc: ProviderError) -> str:
    if exc.code in TERMINAL:
        return "A conexão com o ChatGPT terminou. Conecte de novo na tela de IA e custos."
    if exc.status in (401, 403):
        return "A OpenAI recusou o uso do plano nesta conta ou região."
    return "A OpenAI não respondeu. Tente de novo em alguns minutos."
