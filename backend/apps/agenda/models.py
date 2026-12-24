from django.db import models
from django.db.models import F, Q

from apps.core.db import ContextScopedModel


class Event(ContextScopedModel):
    """Compromisso escrito pelo dono. Calendários externos entram na fase de integrações."""

    title = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    location = models.CharField(max_length=300, blank=True)
    confirmed = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at", "ends_at"]
        indexes = [models.Index(fields=["owner", "starts_at"], name="agenda_start_idx")]
        constraints = [
            models.CheckConstraint(
                name="agenda_end_after_start", condition=Q(ends_at__gt=F("starts_at"))
            )
        ]

    def __str__(self):
        return self.title


def between(start, end):
    """Tudo o que ocupa algum momento do período, inclusive o que começou antes."""
    return Event.objects.filter(starts_at__lt=end, ends_at__gt=start)
