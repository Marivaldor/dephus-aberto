"""Provedores e modelos aceitos. Um modelo fora desta lista não pode ser usado.

Preços em dólares por milhão de tokens, conferidos nas páginas oficiais entre 23 e 25/12/2026.
Quando há preço de pico (DeepSeek), vale o mais alto, para que o teto nunca seja subestimado.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings

MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Provider:
    slug: str
    name: str
    key_url: str = ""
    external: bool = True
    # Só onde a documentação oficial confirma ferramentas pela rota que usamos.
    tools: bool = True
    # O que o dono precisa saber antes de gravar a chave.
    note: str = ""


@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    label: str
    input_price: Decimal
    cached_price: Decimal
    output_price: Decimal

    @property
    def key(self) -> str:
        return f"{self.provider}:{self.name}"

    def cost(self, input_tokens: int, cached_tokens: int, output_tokens: int) -> Decimal:
        fresh = max(input_tokens - cached_tokens, 0)
        total = (
            fresh * self.input_price
            + cached_tokens * self.cached_price
            + output_tokens * self.output_price
        )
        return (total / MILLION).quantize(Decimal("0.000001"))


def _model(provider, name, label, input_price, cached_price, output_price) -> Model:
    prices = (Decimal(p) for p in (input_price, cached_price, output_price))
    return Model(provider, name, label, *prices)


GEMINI = "gemini"
OPENCODE = "opencode"
_PROVIDERS = [
    # https://aistudio.google.com/docs/pricing
    Provider(
        GEMINI,
        "Google Gemini",
        "https://aistudio.google.com/api-keys",
        note="Use a chave de um projeto com faturamento ativo. No nível gratuito, o Google usa as "
        "conversas para melhorar os produtos dele, e pessoas podem ler o conteúdo.",
    ),
    # https://api-docs.deepseek.com/quick_start/pricing
    Provider("deepseek", "DeepSeek", "https://platform.deepseek.com/api_keys"),
    # https://opencode.ai/docs/go. A assinatura cobre as chamadas, e o teto conta o preço de tabela,
    # que é como o plano mede a franquia.
    Provider(
        OPENCODE,
        "OpenCode Go",
        "https://opencode.ai/docs/go/",
        note="Precisa da assinatura Go ativa e da chave de quem assina. O plano foi feito para "
        "agentes de código e o tráfego é monitorado: o OpenCode pode limitar outros usos. Deixe "
        "a opção Use balance desligada lá, para não gastar saldo além da franquia.",
    ),
    Provider("openai", "OpenAI API", "https://platform.openai.com/api-keys"),
    Provider("anthropic", "Claude API", "https://platform.claude.com/"),
]
# Busca na internet, usada só pela pesquisa. Cada crédito vale uma busca básica e entra no teto
# pelo preço cheio, mesmo dentro da franquia grátis: https://docs.tavily.com/documentation/api-credits
SEARCH_PROVIDER = Provider("tavily", "Tavily (busca na internet)", "https://app.tavily.com/")
SEARCH = Model("tavily", "busca", "Busca Tavily", Decimal(8000), Decimal(8000), Decimal(0))
_MODELS = [
    _model(GEMINI, "gemini-helium", "Gemini Helium", "1.50", "0.075", "7.50"),
    _model(GEMINI, "gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", "0.30", "0.03", "2.50"),
    _model(GEMINI, "gemini-4-neon", "Gemini 4 Neon", "3.00", "0.15", "15.00"),
    _model("deepseek", "deepseek-flash", "DeepSeek Flash", "0.30", "0.006", "1.20"),
    _model("deepseek", "deepseek-v4-pro", "DeepSeek V4 Pro", "1.32", "0.044", "3.96"),
    _model(OPENCODE, "deepseek-v4.1-flash", "DeepSeek Flash (Go)", "0.30", "0.006", "1.20"),
    _model(OPENCODE, "glm-5.3-flash", "GLM 5.3 Flash (Go)", "0.15", "0.03", "0.50"),
    _model(OPENCODE, "glm-5.3", "GLM 5.3 (Go)", "1.40", "0.26", "4.40"),
    _model(OPENCODE, "kimi-k3.1-pro", "Kimi K3.1 Pro (Go)", "2.00", "0.20", "10.00"),
    _model("openai", "gpt-6-luna", "GPT-6 Luna", "0.10", "0.01", "0.50"),
    _model("anthropic", "claude-haiku-5-5", "Claude Haiku 5.5", "0.10", "0.01", "0.50"),
    _model("anthropic", "claude-opus-5-6", "Claude Opus 5.6", "4.00", "0.20", "20.00"),
]
# Usa a franquia do plano, sem custo em dólares. O modelo real é o escolhido na conexão.
_PLAN_PROVIDER = Provider("chatgpt", "Plano do ChatGPT")
_PLAN_MODEL = _model("chatgpt", "plano", "Plano do ChatGPT", "0", "0", "0")
_SIMULATED_PROVIDER = Provider("simulado", "Simulado", external=False)
_SIMULATED_MODELS = [
    _model("simulado", "fluente", "Simulado", "1", "0.1", "2"),
    _model("simulado", "indisponivel", "Simulado fora do ar", "1", "0.1", "2"),
]


def providers() -> dict[str, Provider]:
    plan = [_PLAN_PROVIDER] if settings.CHATGPT_PLAN else []
    items = [
        *_PROVIDERS,
        SEARCH_PROVIDER,
        *plan,
        *([_SIMULATED_PROVIDER] if settings.AI_SIMULATED else []),
    ]
    return {p.slug: p for p in items}


def models() -> dict[str, Model]:
    plan = [_PLAN_MODEL] if settings.CHATGPT_PLAN else []
    items = [*_MODELS, *plan, *(_SIMULATED_MODELS if settings.AI_SIMULATED else [])]
    return {m.key: m for m in items}
