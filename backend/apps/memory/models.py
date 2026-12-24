from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.core.db import ContextScopedModel


class Kind(models.TextChoices):
    PREFERENCE = "preferencia", "Preferência"
    FACT = "fato", "Fato"
    DECISION = "decisao", "Decisão"
    GOAL = "objetivo", "Objetivo"
    PERSON = "pessoa", "Pessoa"
    PROCEDURE = "procedimento", "Procedimento"


class Status(models.TextChoices):
    PENDING = "sugerida", "Para revisar"
    ACTIVE = "ativa", "Ativa"
    REPLACED = "substituida", "Substituída"


class Origin(models.TextChoices):
    MANUAL = "manual", "Escrita por você"
    CHAT = "chat", "Sugerida em uma conversa"
    IMPORT = "importacao", "Importada de arquivo"
    MEETING = "reuniao", "Decisão de uma ata aprovada"


class MemoryQuerySet(models.QuerySet):
    def usable(self):
        """Só o que o dono confirmou e ainda vale pode chegar a um modelo."""
        today = timezone.localdate()
        return self.filter(status=Status.ACTIVE).filter(
            Q(valid_until=None) | Q(valid_until__gte=today)
        )


class MemoryItem(ContextScopedModel):
    kind = models.CharField(max_length=15, choices=Kind.choices)
    text = models.CharField(max_length=1000)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    inferred = models.BooleanField(default=False)  # dedução do modelo, não dita pelo dono
    confidence = models.PositiveSmallIntegerField(default=100, validators=[MaxValueValidator(100)])
    importance = models.PositiveSmallIntegerField(
        default=3, validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    valid_until = models.DateField(null=True, blank=True)
    origin = models.CharField(max_length=12, choices=Origin.choices, default=Origin.MANUAL)
    # Identificador simples: a memória sobrevive à exclusão da conversa que a originou.
    origin_conversation = models.UUIDField(null=True)
    # Em uma sugestão, a memória ativa que ela contradiz.
    conflicts_with = models.ForeignKey(
        "self", null=True, on_delete=models.SET_NULL, related_name="challengers"
    )
    replaced_by = models.ForeignKey(
        "self", null=True, on_delete=models.SET_NULL, related_name="replaces"
    )
    replaced_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = MemoryQuerySet.as_manager()

    class Meta:
        ordering = ["-importance", "-updated_at"]
        indexes = [models.Index(fields=["context", "status"], name="memory_status_idx")]

    def __str__(self):
        return self.text[:60]


class ForgottenMemory(ContextScopedModel):
    """Impressão digital do que foi excluído ou recusado, sem guardar o texto.

    Impede que a mesma frase volte como sugestão e avisa em uma importação.
    """

    fingerprint = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["context", "fingerprint"], name="memory_forgotten")
        ]

    def __str__(self):
        return self.fingerprint[:12]
