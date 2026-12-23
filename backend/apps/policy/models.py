from django.db import models

from apps.core.db import ContextScopedModel, OwnedModel


class PolicyState(OwnedModel):
    """Parada geral. Enquanto `stopped_at` tiver data, nada autônomo acontece."""

    stopped_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="policy_state_unique")]

    def __str__(self):
        return "parado" if self.stopped_at else "ativo"


class ToolAuthorization(ContextScopedModel):
    """Autorização permanente para uma ferramenta agir sem perguntar, em um contexto."""

    tool = models.CharField(max_length=60)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["context", "tool"], name="policy_authorization_unique")
        ]

    def __str__(self):
        return self.tool


class Status(models.TextChoices):
    PENDING = "pendente", "Aguardando você"
    APPROVED = "aprovada", "Na fila de execução"
    DONE = "concluida", "Concluída"
    REJECTED = "recusada", "Recusada"
    EXPIRED = "expirada", "Expirada"
    CANCELLED = "cancelada", "Cancelada"
    FAILED = "falhou", "Falhou"


class ActionRequest(ContextScopedModel):
    """Uma ação com argumentos fixos. A aprovação vale uma vez e só para estes argumentos."""

    tool = models.CharField(max_length=60)
    summary = models.CharField(max_length=300)
    arguments = models.JSONField()
    preview = models.JSONField(default=list)  # o que o dono vê antes de decidir
    fingerprint = models.CharField(max_length=64)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    automatic = models.BooleanField(default=False)  # liberada por autorização permanente
    source = models.CharField(max_length=40)
    reference = models.UUIDField(null=True)
    expires_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    result = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["context", "fingerprint"],
                condition=models.Q(status__in=["pendente", "aprovada"]),
                name="policy_one_open_request",
            )
        ]

    def __str__(self):
        return self.summary
