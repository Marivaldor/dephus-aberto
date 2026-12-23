from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.db import OwnedModel


class ProviderCredential(OwnedModel):
    provider = models.SlugField(max_length=40)
    api_key = models.TextField()  # cifrada por apps.core.crypto
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "provider"], name="ai_credential_unique")
        ]

    def __str__(self):
        return self.provider


class ChatGPTConnection(OwnedModel):
    """Login do ChatGPT deste servidor. O registro e o identificador ficam após desconectar."""

    host_id = models.CharField(max_length=60)
    client_id = models.CharField(max_length=200, blank=True)
    subject = models.CharField(max_length=200, blank=True)
    email = models.CharField(max_length=254, blank=True)
    access_token = models.TextField(blank=True)  # cifrado por apps.core.crypto
    refresh_token = models.TextField(blank=True)  # cifrado por apps.core.crypto
    expires_at = models.DateTimeField(null=True)
    model = models.CharField(max_length=120, blank=True)
    available_models = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="ai_chatgpt_unique")]

    def __str__(self):
        return self.email or "não conectado"


class AISettings(OwnedModel):
    primary_model = models.CharField(max_length=120, blank=True)
    fallback_model = models.CharField(max_length=120, blank=True)
    monthly_limit_usd = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("20.00"),
        validators=[MinValueValidator(Decimal(0))],
    )

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="ai_settings_unique")]

    def __str__(self):
        return self.primary_model or "sem modelo"


class Budget(OwnedModel):
    """Teto mensal de um agente ou, com `task` preenchido, de uma tarefa dele."""

    agent = models.SlugField(max_length=60)
    task = models.SlugField(max_length=60, blank=True)
    monthly_limit_usd = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal(0))]
    )

    class Meta:
        ordering = ["agent", "task"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "agent", "task"], name="ai_budget_unique")
        ]

    def __str__(self):
        return f"{self.agent}/{self.task or '*'}"


class UsageStatus(models.TextChoices):
    RESERVED = "reservado", "Reservado"
    REPORTED = "informado", "Informado pelo provedor"
    ESTIMATED = "estimado", "Estimado"


class UsageRecord(OwnedModel):
    """Custo de cada chamada. O valor máximo é reservado antes e corrigido depois.

    O contexto é um identificador simples: excluir uma conversa ou contexto não apaga o gasto.
    """

    context_id = models.UUIDField()
    agent = models.SlugField(max_length=60)
    task = models.SlugField(max_length=60)
    reference = models.UUIDField(null=True)
    model = models.CharField(max_length=120)
    status = models.CharField(max_length=12, choices=UsageStatus.choices)
    input_tokens = models.PositiveIntegerField(default=0)
    cached_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6)
    failure = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["owner", "created_at"], name="ai_usage_month_idx")]

    def __str__(self):
        return f"{self.model} {self.cost_usd}"
