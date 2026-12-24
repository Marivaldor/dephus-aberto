from datetime import timedelta

from django.db import models
from django.utils import timezone

from apps.core.db import ContextScopedModel

STALE = timedelta(hours=6)


class State(models.TextChoices):
    CHECKING = "conferindo", "Conferindo"
    CONNECTED = "conectado", "Conectado"
    BLOCKED = "suspenso", "Suspenso"  # só volta quando o dono pedir


class Server(ContextScopedModel):
    """Um servidor MCP, sempre em um só contexto. Nada do que ele diz sobre si é confiável."""

    name = models.CharField(max_length=60)  # dado pelo dono
    url = models.CharField(max_length=500)
    token = models.TextField(blank=True)  # cifrado; vazio é servidor sem senha
    state = models.CharField(max_length=12, choices=State.choices, default=State.CHECKING)
    version = models.CharField(max_length=10, blank=True)  # do protocolo, já combinada
    failures = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)
    gap = models.CharField(max_length=200, blank=True)  # o que não coube na leitura
    next_at = models.DateTimeField(default=timezone.now)
    checked_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["context", "url"], name="mcp_server_once"),
            models.UniqueConstraint(fields=["context", "name"], name="mcp_server_name"),
        ]

    def __str__(self):
        return self.name

    @property
    def is_stale(self) -> bool:
        return (self.checked_at or self.created_at) < timezone.now() - STALE


class Mode(models.TextChoices):
    OFF = "", "Desligada"
    ASK = "perguntar", "Perguntar a cada uso"
    FREE = "livre", "Usar sem perguntar"


class ServerTool(ContextScopedModel):
    """Uma ferramenta anunciada. Só vale a definição que o dono leu: se mudar, ela para."""

    server = models.ForeignKey(Server, on_delete=models.CASCADE, related_name="tools")
    name = models.CharField(max_length=128)
    title = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    schema = models.JSONField(default=dict)
    read_only = models.BooleanField(default=False)  # é o servidor que diz
    fingerprint = models.CharField(max_length=64)
    problem = models.CharField(max_length=200, blank=True)  # por que não pode ser liberada
    mode = models.CharField(max_length=10, choices=Mode.choices, blank=True)
    approved = models.CharField(max_length=64, blank=True)  # impressão digital do que foi lido
    approved_text = models.TextField(blank=True)  # para mostrar o que mudou

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["server", "name"], name="mcp_tool_once"),
        ]

    def __str__(self):
        return self.title or self.name

    @property
    def changed(self) -> bool:
        return bool(self.mode) and self.fingerprint != self.approved

    @property
    def usable(self) -> bool:
        return bool(self.mode) and not self.changed and not self.problem


class Status(models.TextChoices):
    QUEUED = "na_fila", "Na fila"
    RUNNING = "executando", "Executando"
    DONE = "concluida", "Concluída"
    REFUSED = "recusada", "O servidor recusou"
    UNCERTAIN = "incerta", "Sem confirmação"
    FAILED = "falhou", "Falhou"
    CANCELLED = "cancelada", "Cancelada"


class Call(ContextScopedModel):
    """Um uso aprovado. O protocolo não tem como perguntar se um pedido chegou, então ele nunca é
    repetido depois de sair daqui."""

    server = models.ForeignKey(Server, on_delete=models.SET_NULL, null=True, related_name="calls")
    server_name = models.CharField(max_length=60)
    tool = models.CharField(max_length=128)
    fingerprint = models.CharField(max_length=64)
    arguments = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    retry_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)
    result = models.TextField(blank=True)  # texto do servidor: dado, nunca instrução
    created_at = models.DateTimeField(auto_now_add=True)
    changed_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.tool
