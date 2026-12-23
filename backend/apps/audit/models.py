import uuid

from django.db import models
from django.utils import timezone


class AuditEvent(models.Model):
    """Trilha de auditoria. O banco aceita inserção e recusa alteração ou exclusão.

    Usuário e contexto são guardados como identificadores simples, sem chave estrangeira,
    para que o registro sobreviva à exclusão deles.
    """

    rls_required = True
    append_only = True

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    user_id = models.UUIDField(null=True)
    context_id = models.UUIDField(null=True)
    action = models.CharField(max_length=80)
    target = models.CharField(max_length=200, blank=True)
    ip = models.GenericIPAddressField(null=True)
    details = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["-created_at", "-id"], name="audit_recent_idx")]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action}"
