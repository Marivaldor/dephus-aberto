from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.contexts.models import unblocked
from apps.core.db import ContextScopedModel


class Status(models.TextChoices):
    OPEN = "preparo", "Em preparação"
    READING = "lendo", "Organizando a ata"
    CANCELLING = "cancelando", "Interrupção solicitada"
    REVIEW = "revisao", "Ata para você revisar"
    APPROVED = "aprovada", "Ata aprovada"


# Situações em que um processo está, ou deveria estar, lendo a transcrição.
ACTIVE = [Status.READING, Status.CANCELLING]


class Kind(models.TextChoices):
    DECISION = "decisao", "Decisão"
    PROPOSAL = "proposta", "Proposta discutida"
    PENDING = "pendencia", "Pendência"
    QUESTION = "duvida", "Dúvida em aberto"


class Meeting(ContextScopedModel):
    """Uma reunião: a pauta antes, a transcrição importada e a ata depois."""

    title = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    event = models.ForeignKey(
        "agenda.Event", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    participants = models.JSONField(default=list)
    agenda = models.JSONField(default=list)
    topics = models.JSONField(default=list)  # assuntos, escritos pela IA ou pelo dono
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    reason = models.CharField(max_length=300, blank=True)  # por que a leitura parou
    version = models.PositiveIntegerField(default=1)  # muda a cada alteração da ata
    total_lines = models.PositiveIntegerField(default=0)
    read_lines = models.PositiveIntegerField(default=0)
    budget_usd = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("0.50"),
        validators=[MinValueValidator(Decimal("0.05")), MaxValueValidator(Decimal(20))],
    )
    approved_at = models.DateTimeField(null=True)
    # Cópia da ata em Arquivos, quando o dono pediu.
    document = models.ForeignKey(
        "knowledge.Document", on_delete=models.SET_NULL, null=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)  # início da leitura mais recente
    finished_at = models.DateTimeField(null=True)
    lease = models.UUIDField(null=True)  # o processo que está trabalhando agora
    worked_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-starts_at"]
        indexes = [models.Index(fields=["owner", "-starts_at"], name="meetings_recent_idx")]

    def __str__(self):
        return self.title


class Transcript(ContextScopedModel):
    """Texto importado, separado para que as listas nunca o carreguem. É conteúdo externo: dado,
    nunca instrução."""

    meeting = models.OneToOneField(Meeting, on_delete=models.CASCADE, related_name="transcript")
    name = models.CharField(max_length=200, blank=True)
    lines = models.JSONField()  # [{"speaker", "time", "text"}]
    consent_at = models.DateTimeField()  # quando o dono declarou ter autorização
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name or str(self.meeting_id)


class Item(ContextScopedModel):
    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="items")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    text = models.CharField(max_length=500)
    responsible = models.CharField(max_length=120, blank=True)
    due_date = models.DateField(null=True, blank=True)
    due_words = models.CharField(max_length=80, blank=True)  # o prazo como foi dito
    # Trecho de origem. Vazio quando o dono escreveu o item.
    line = models.PositiveIntegerField(null=True)
    quote = models.CharField(max_length=1500, blank=True)
    edited = models.BooleanField(default=False)
    task = models.ForeignKey("todo.Task", on_delete=models.SET_NULL, null=True, related_name="+")
    memory = models.ForeignKey(
        "memory.MemoryItem", on_delete=models.SET_NULL, null=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = [models.F("line").asc(nulls_last=True), "created_at"]

    def __str__(self):
        return self.text


def visible():
    """Reunião de contexto que perdeu a autorização não aparece em lugar nenhum."""
    return Meeting.objects.filter(unblocked("context__")).select_related("context")


def approved_items():
    """Itens de atas aprovadas: é o que vale como histórico."""
    found = Item.objects.filter(unblocked("context__"), meeting__status=Status.APPROVED)
    return found.select_related("meeting", "task")
