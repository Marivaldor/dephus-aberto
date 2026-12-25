from django.db import models

from apps.core.db import ContextScopedModel
from apps.knowledge.models import Chunk, Document
from apps.memory.models import MemoryItem
from apps.policy.models import ActionRequest


class Conversation(ContextScopedModel):
    title = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["context", "-updated_at"], name="chat_recent_idx")]

    def __str__(self):
        return self.title


class Role(models.TextChoices):
    USER = "user", "Dono"
    ASSISTANT = "assistant", "Dephus"


class Status(models.TextChoices):
    QUEUED = "queued", "Na fila"
    RUNNING = "running", "Respondendo"
    DONE = "done", "Concluída"
    STOPPED = "stopped", "Interrompida"
    FAILED = "failed", "Falhou"


ACTIVE = [Status.QUEUED, Status.RUNNING]


class Message(ContextScopedModel):
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    role = models.CharField(max_length=10, choices=Role.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DONE)
    content = models.TextField(blank=True)
    model = models.CharField(max_length=120, blank=True)
    error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)
    # Escolhido por quem envia: repetir um envio sem confirmação não repete a pergunta.
    client_id = models.UUIDField(null=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["conversation", "created_at"], name="chat_order_idx")]
        constraints = [
            # Uma resposta por vez em cada conversa, mesmo com dois aparelhos abertos.
            models.UniqueConstraint(
                fields=["conversation"],
                condition=models.Q(status__in=["queued", "running"]),
                name="chat_single_active_reply",
            ),
            models.UniqueConstraint(fields=["owner", "client_id"], name="chat_sent_once"),
        ]

    def __str__(self):
        return f"{self.role}: {self.content[:40]}"


class Attachment(ContextScopedModel):
    """Arquivo que o dono anexou a uma pergunta. Vale para o resto da conversa."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="attachments")
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="attachments")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["message", "document"], name="chat_attached_once")
        ]

    def __str__(self):
        return f"{self.message_id} {self.document_id}"


class MemoryUse(ContextScopedModel):
    """Memórias entregues ao modelo em cada resposta, para que a origem fique visível."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="memory_uses")
    memory = models.ForeignKey(MemoryItem, on_delete=models.CASCADE, related_name="uses")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["message", "memory"], name="chat_memory_use")
        ]

    def __str__(self):
        return f"{self.message_id} {self.memory_id}"


class FileUse(ContextScopedModel):
    """Trechos entregues ao modelo em cada resposta, com o número usado na citação."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="file_uses")
    chunk = models.ForeignKey(Chunk, on_delete=models.CASCADE, related_name="uses")
    number = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["message", "number"], name="chat_file_use")]

    def __str__(self):
        return f"{self.message_id} [{self.number}]"


class ToolCall(ContextScopedModel):
    """Cada ferramenta que o modelo pediu em uma resposta, para o dono conferir."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="tool_calls")
    position = models.PositiveSmallIntegerField()
    tool = models.CharField(max_length=60)
    label = models.CharField(max_length=120)
    arguments = models.TextField(blank=True)
    ok = models.BooleanField()
    result = models.TextField(blank=True)
    duration_ms = models.PositiveIntegerField()
    action = models.ForeignKey(ActionRequest, on_delete=models.SET_NULL, null=True)
    # Pedido ambíguo: o dono escolhe uma destas ações prontas, e só então nasce o pedido.
    options = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["message", "position"], name="chat_tool_call")
        ]

    def __str__(self):
        return f"{self.message_id} {self.tool}"
