from datetime import time

from django.core.validators import MaxValueValidator
from django.db import models

from apps.core.db import ContextScopedModel, OwnedModel


class NotificationSettings(OwnedModel):
    """Silêncio e limite. O que ficou retido chega agrupado no fim do silêncio."""

    quiet_start = models.TimeField(default=time(22, 0))
    quiet_end = models.TimeField(default=time(7, 0))
    daily_limit = models.PositiveSmallIntegerField(default=5, validators=[MaxValueValidator(100)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner"], name="notification_settings_unique")
        ]

    def __str__(self):
        return f"{self.quiet_start} a {self.quiet_end}"


class Kind(models.TextChoices):
    ALERT = "alerta", "Alerta"
    SUGGESTION = "sugestao", "Sugestão"
    APPROVAL = "aprovacao", "Aprovação"
    INFO = "informe", "Informe"


class Hold(models.TextChoices):
    NONE = "", "Entregue na hora"
    SUMMARY = "resumo", "Assunto para o resumo"
    QUIET = "silencio", "Horário de silêncio"
    LIMIT = "limite", "Limite diário"


class Notification(ContextScopedModel):
    kind = models.CharField(max_length=10, choices=Kind.choices)
    title = models.CharField(max_length=200)
    body = models.CharField(max_length=1000, blank=True)
    link = models.CharField(max_length=200, blank=True)
    critical = models.BooleanField(default=False)
    source = models.SlugField(max_length=40)  # coletor que originou o aviso
    reference = models.UUIDField(null=True)  # sinal que originou o aviso
    hold = models.CharField(max_length=10, choices=Hold.choices, default=Hold.NONE, blank=True)
    deliver_at = models.DateTimeField()
    delivered_at = models.DateTimeField(null=True)
    batch = models.UUIDField(null=True)  # avisos entregues juntos
    read_at = models.DateTimeField(null=True)
    feedback = models.SmallIntegerField(null=True)  # 1: útil, -1: menos disso
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-delivered_at", "-created_at"]
        indexes = [models.Index(fields=["owner", "delivered_at"], name="notification_delivery_idx")]

    def __str__(self):
        return self.title
