from django.db import models

from apps.core.db import ContextScopedModel
from apps.knowledge.models import Chunk
from apps.memory.models import MemoryItem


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

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["conversation", "created_at"], name="chat_order_idx")]
        constraints = [
            # Uma resposta por vez em cada conversa, mesmo com dois aparelhos abertos.
            models.UniqueConstraint(
                fields=["conversation"],
                condition=models.Q(status__in=["queued", "running"]),
                name="chat_single_active_reply",
            )
        ]

    def __str__(self):
        return f"{self.role}: {self.content[:40]}"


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
