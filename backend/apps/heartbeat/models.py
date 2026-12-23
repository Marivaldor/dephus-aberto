from django.db import models
from django.utils import timezone

from apps.core.db import ContextScopedModel, OwnedModel


class CollectorRule(OwnedModel):
    collector = models.SlugField(max_length=40)
    enabled = models.BooleanField(default=True)
    threshold = models.PositiveIntegerField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "collector"], name="heartbeat_rule_unique")
        ]

    def __str__(self):
        return self.collector


class Outcome(models.IntegerChoices):
    IGNORE = 1, "Ignorar"
    TRACK = 2, "Só acompanhar"
    SUMMARY = 3, "Incluir no resumo"
    NOTIFY = 4, "Avisar"
    SUGGEST = 5, "Sugerir uma ação"
    ASK = 6, "Pedir aprovação"
    ACT = 7, "Executar com autorização"


class Signal(ContextScopedModel):
    """Uma situação em aberto. Enquanto não piora nem ganha itens novos, não avisa de novo."""

    collector = models.SlugField(max_length=40)
    subject = models.CharField(max_length=200)
    title = models.CharField(max_length=200)
    detail = models.CharField(max_length=1000, blank=True)
    level = models.PositiveSmallIntegerField(default=1)
    items = models.JSONField(default=list)
    score = models.PositiveSmallIntegerField(default=0)
    outcome = models.PositiveSmallIntegerField(choices=Outcome.choices, default=Outcome.TRACK)
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)
    occurrences = models.PositiveIntegerField(default=1)
    resolved_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-score", "first_seen"]
        constraints = [
            models.UniqueConstraint(
                fields=["context", "collector", "subject"],
                condition=models.Q(resolved_at=None),
                name="heartbeat_open_signal",
            )
        ]

    def __str__(self):
        return self.title


class Decision(ContextScopedModel):
    signal = models.ForeignKey(Signal, on_delete=models.CASCADE, related_name="decisions")
    outcome = models.PositiveSmallIntegerField(choices=Outcome.choices)
    score = models.PositiveSmallIntegerField()
    reason = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.reason


class HeartbeatRun(OwnedModel):
    created_at = models.DateTimeField(auto_now_add=True)
    failures = models.JSONField(default=list)  # chaves dos coletores que falharam

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "-created_at"], name="heartbeat_run_idx")]

    def __str__(self):
        return str(self.created_at)
