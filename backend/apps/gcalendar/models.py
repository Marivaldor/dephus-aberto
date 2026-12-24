from django.db import models

from apps.agenda.models import Calendar
from apps.core.db import ContextScopedModel, OwnedModel


class State(models.TextChoices):
    CHECKING = "conferindo", "Conferindo a chave"
    CONNECTED = "conectado", "Conectado"
    BLOCKED = "suspenso", "Suspenso"  # só volta quando o dono pedir
    REVOKED = "revogado", "Desconectado"


class Connection(OwnedModel):
    """A chave de uma conta de serviço do dono. Ela só alcança o que for compartilhado com ela."""

    key = models.TextField(blank=True)  # cifrada; também identifica a conexão vigente
    email = models.CharField(max_length=300, blank=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.CHECKING)
    connected_at = models.DateTimeField(null=True)
    failures = models.PositiveSmallIntegerField(default=0)
    retry_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="gcalendar_one_per_owner")]

    def __str__(self):
        return self.state


class Status(models.TextChoices):
    QUEUED = "na_fila", "Na fila"
    SENDING = "enviando", "Enviando"
    VERIFYING = "conferindo", "Conferindo se chegou"
    SENT = "enviada", "Criado no Google"
    UNCERTAIN = "incerta", "Sem confirmação"
    FAILED = "falhou", "Falhou"
    CANCELLED = "cancelada", "Cancelado"


class Submission(ContextScopedModel):
    """Um compromisso já aprovado. O código dele no Google é escolhido aqui, então repetir o pedido
    não cria outro."""

    calendar = models.ForeignKey(Calendar, on_delete=models.SET_NULL, null=True, related_name="+")
    calendar_name = models.CharField(max_length=300)
    title = models.CharField(max_length=200)
    location = models.CharField(max_length=300, blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    doubtful = models.BooleanField(default=False)  # alguma tentativa pode ter chegado
    retry_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)
    url = models.CharField(max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    changed_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["owner", "status"], name="gcalendar_status_idx")]

    def __str__(self):
        return f"{self.title}: {self.status}"

    @property
    def event_id(self) -> str:
        """O Google aceita de 5 a 1024 caracteres, com letras de a até v e números."""
        return f"dephus{self.pk.hex}"
