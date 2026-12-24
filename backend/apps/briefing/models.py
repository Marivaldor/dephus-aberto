import datetime

from django.db import models
from django.utils import timezone

from apps.core.db import ContextScopedModel, OwnedModel


class BriefingSettings(OwnedModel):
    """O agendamento nasce desligado: o dono escolhe se quer o resumo automático."""

    enabled = models.BooleanField(default=False)
    time = models.TimeField(default=datetime.time(7, 30))
    work_start = models.TimeField(default=datetime.time(8, 0))
    work_end = models.TimeField(default=datetime.time(18, 0))

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="briefing_settings_unique")]

    def __str__(self):
        return f"{self.time:%H:%M}" if self.enabled else "desligado"


class Briefing(OwnedModel):
    """Resumo de um dia. Repetir a geração atualiza este mesmo registro."""

    date = models.DateField()
    generated_at = models.DateTimeField(default=timezone.now)
    scheduled_at = models.DateTimeField(null=True)  # preenchido uma vez, junto com o aviso
    # Nada aqui traz conteúdo de um contexto: só horários e a situação de cada fonte.
    free = models.JSONField(default=list)
    sources = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "date"], name="briefing_one_per_day")
        ]

    def __str__(self):
        return str(self.date)


class Section(models.TextChoices):
    CONFLICT = "conflito", "Conflitos de agenda"
    ACTION = "acao", "Exige ação hoje"
    MEETING = "agenda", "Agenda de hoje"
    ALERT = "alerta", "Situações em aberto"
    PENDING = "pendencia", "Pendências com campos em aberto"
    DECISION = "decisao", "Decisões recentes"
    PROJECT = "projeto", "Projetos no GitHub"
    FOCUS = "foco", "Blocos de foco sugeridos"


class Nature(models.TextChoices):
    CONFIRMED = "confirmado", "Confirmado"
    INFERRED = "inferencia", "Inferência"
    SUGGESTED = "sugestao", "Sugestão"


class BriefingItem(ContextScopedModel):
    briefing = models.ForeignKey(Briefing, on_delete=models.CASCADE, related_name="items")
    section = models.CharField(max_length=12, choices=Section.choices)
    nature = models.CharField(max_length=12, choices=Nature.choices, default=Nature.CONFIRMED)
    title = models.CharField(max_length=300)
    detail = models.CharField(max_length=500, blank=True)
    link = models.CharField(max_length=300, blank=True)
    # Itens relacionados por palavras em comum: [{"text": ..., "link": ...}]
    related = models.JSONField(default=list)
    position = models.PositiveIntegerField()

    class Meta:
        ordering = ["position"]

    def __str__(self):
        return self.title
