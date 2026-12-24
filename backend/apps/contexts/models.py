import uuid

from django.conf import settings
from django.db import models


class AutonomyLevel(models.IntegerChoices):
    OBSERVER = 0, "Observador"
    ASSISTANT = 1, "Assistente"
    COPILOT = 2, "Copiloto"
    EXECUTOR = 3, "Executor"
    SUPERVISED = 4, "Autônomo supervisionado"


def unblocked(prefix="") -> models.Q:
    """Contexto que não exige autorização formal, ou que já a tem."""
    needs, has = f"{prefix}requires_authorization", f"{prefix}authorization_reference"
    return models.Q(**{needs: False}) | ~models.Q(**{has: ""})


class Context(models.Model):
    """Fronteira de dados: pessoal, profissional, empresa, desenvolvimento e infraestrutura."""

    rls_required = True

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="contexts"
    )
    slug = models.SlugField(max_length=40)
    name = models.CharField(max_length=80)
    position = models.PositiveSmallIntegerField(default=0)
    autonomy_level = models.PositiveSmallIntegerField(
        choices=AutonomyLevel.choices, default=AutonomyLevel.ASSISTANT
    )
    external_ai_allowed = models.BooleanField(default=False)
    requires_authorization = models.BooleanField(default=False)
    authorization_reference = models.CharField(max_length=300, blank=True)
    # Pede ao modelo sugestões de memória após cada resposta. Tem custo e depende de IA liberada.
    suggest_memories = models.BooleanField(default=True)
    # Deixa o modelo consultar dados do contexto e preparar propostas durante a conversa.
    chat_tools = models.BooleanField(default=False)
    retention_days = models.PositiveIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["position", "name"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "slug"], name="context_owner_slug"),
            models.CheckConstraint(
                name="context_autonomy_range",
                condition=models.Q(autonomy_level__gte=0, autonomy_level__lte=4),
            ),
            models.CheckConstraint(
                name="context_ai_needs_authorization",
                condition=models.Q(external_ai_allowed=False)
                | models.Q(requires_authorization=False)
                | ~models.Q(authorization_reference=""),
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def is_blocked(self) -> bool:
        """Exige autorização formal e ainda não a tem: nada dele vai a serviços externos."""
        return self.requires_authorization and not self.authorization_reference
