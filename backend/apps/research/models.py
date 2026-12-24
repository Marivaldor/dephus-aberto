from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.db import ContextScopedModel


class Status(models.TextChoices):
    PLANNING = "planejando", "Preparando as buscas"
    REVIEW = "revisao", "Aguardando você conferir as buscas"
    QUEUED = "na-fila", "Na fila"
    RUNNING = "pesquisando", "Pesquisando"
    PAUSING = "pausando", "Pausa solicitada"
    PAUSED = "pausada", "Pausada"
    CANCELLING = "cancelando", "Cancelamento solicitado"
    CANCELLED = "cancelada", "Cancelada"
    DONE = "concluida", "Concluída"
    PARTIAL = "parcial", "Encerrada com relatório parcial"
    FAILED = "falhou", "Falhou"


# Situações em que um processo está, ou deveria estar, trabalhando.
ACTIVE = [Status.PLANNING, Status.QUEUED, Status.RUNNING, Status.PAUSING, Status.CANCELLING]
RESUMABLE = [Status.PAUSED, Status.PARTIAL, Status.FAILED]


class Research(ContextScopedModel):
    """Uma pesquisa. Só as buscas aprovadas pelo dono saem para a internet."""

    question = models.CharField(max_length=500)
    scope = models.CharField(max_length=2000, blank=True)
    domains = models.JSONField(default=list)  # vazio: qualquer site público
    links = models.JSONField(default=list)  # páginas escolhidas pelo dono
    plan = models.ForeignKey(
        "planning.Plan", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    budget_usd = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("0.50"),
        validators=[MinValueValidator(Decimal("0.05")), MaxValueValidator(Decimal(20))],
    )
    minutes = models.PositiveSmallIntegerField(
        default=20, validators=[MinValueValidator(1), MaxValueValidator(240)]
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNING)
    reason = models.CharField(max_length=300, blank=True)  # por que parou ou falhou
    searches = models.JSONField(default=list)  # [{"text", "status", "found", "attempts"}]
    findings = models.JSONField(default=list)  # [{"claim", "quote", "source"}]
    report = models.JSONField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    deadline_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    lease = models.UUIDField(null=True)  # o processo que está trabalhando agora
    worked_at = models.DateTimeField(null=True)  # início do passo mais recente

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "-created_at"], name="research_recent_idx")]

    def __str__(self):
        return self.question


class Source(ContextScopedModel):
    """Página encontrada. O texto é conteúdo externo: dado, nunca instrução."""

    research = models.ForeignKey(Research, on_delete=models.CASCADE, related_name="sources")
    number = models.PositiveSmallIntegerField()
    search = models.PositiveSmallIntegerField()  # posição da busca que a trouxe
    url = models.URLField(max_length=2000)
    title = models.CharField(max_length=300, blank=True)
    published = models.CharField(max_length=40, blank=True)  # como a busca informou
    primary = models.BooleanField(null=True)  # classificação feita pela IA
    text = models.TextField(blank=True)
    read = models.BooleanField(default=False)
    retrieved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(fields=["research", "number"], name="research_source_number")
        ]

    def __str__(self):
        return self.url


class Event(ContextScopedModel):
    """O que aconteceu, em uma frase, sem texto de página nem raciocínio do modelo."""

    research = models.ForeignKey(Research, on_delete=models.CASCADE, related_name="events")
    text = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return self.text
