from django.db import models

from apps.core.db import ContextScopedModel, OwnedModel
from apps.notifications.models import Notification


class State(models.TextChoices):
    READY = "pronto", "Configurado"
    BLOCKED = "suspenso", "Suspenso"  # só volta quando o dono gravar outra chave


class Connection(OwnedModel):
    """O projeto do Firebase que pertence ao dono."""

    key = models.TextField()  # cifrada; também identifica a conexão vigente
    project = models.CharField(max_length=60)
    # Identificação pública do projeto, que o aplicativo usa para se registrar. Não é segredo.
    options = models.JSONField()
    state = models.CharField(max_length=10, choices=State.choices, default=State.READY)
    since = models.DateTimeField(auto_now_add=True)  # avisos anteriores não são enviados
    test_requested = models.BooleanField(default=False)
    sent_at = models.DateTimeField(null=True)
    failures = models.PositiveSmallIntegerField(default=0)
    retry_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="push_one_per_owner")]

    def __str__(self):
        return f"{self.project}: {self.state}"


class Device(OwnedModel):
    """Um aplicativo registrado. Vale enquanto a sessão dele existir."""

    fid = models.CharField(max_length=200)  # código da instalação, dado pelo Firebase
    session = models.BigIntegerField()  # sessão do aplicativo, conferida a cada envio
    name = models.CharField(max_length=60)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "fid"], name="push_device_once"),
            models.UniqueConstraint(fields=["owner", "session"], name="push_session_once"),
        ]

    def __str__(self):
        return self.name


class Sent(ContextScopedModel):
    """Aviso que já tocou o celular."""

    notification = models.OneToOneField(Notification, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.notification_id)
