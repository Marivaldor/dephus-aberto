from django.db import models

from apps.core.db import ContextScopedModel, OwnedModel


class KeepDays(models.IntegerChoices):
    NONE = 0, "Não guardar"
    DAY = 1, "1 dia"
    WEEK = 7, "7 dias"
    MONTH = 30, "30 dias"


class Preferences(OwnedModel):
    enabled = models.BooleanField(default=True)  # mostra o microfone no chat
    read_aloud = models.BooleanField(default=False)  # lê cada resposta nova
    # Vozes do navegador que enviam o texto a um serviço externo. Nunca em contexto bloqueado.
    online_voices = models.BooleanField(default=False)
    keep_days = models.PositiveSmallIntegerField(choices=KeepDays.choices, default=KeepDays.NONE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="voice_one_per_owner")]

    def __str__(self):
        return self.get_keep_days_display()


class Recording(ContextScopedModel):
    """Áudio de um ditado, só quando o dono pede para guardar."""

    audio = models.TextField()  # cifrado
    kind = models.CharField(max_length=40)
    seconds = models.FloatField()
    text = models.TextField(blank=True)  # como saiu da transcrição, antes da revisão
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.seconds} s"
