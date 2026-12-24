from datetime import timedelta

from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from apps.core.db import ContextScopedModel

STALE = timedelta(minutes=30)


class Calendar(ContextScopedModel):
    """Calendário externo, de um só contexto. Nasce só para leitura. Quem lê e escreve nele é o
    módulo do provedor; aqui fica só o que os compromissos copiados precisam."""

    provider = models.CharField(max_length=20)
    external_id = models.CharField(max_length=300)
    name = models.CharField(max_length=200, blank=True)
    role = models.CharField(max_length=40, blank=True)  # acesso que o provedor deu
    can_write = models.BooleanField(default=False)
    sync_token = models.TextField(blank=True)  # vazio lê a janela inteira
    full_at = models.DateTimeField(null=True)
    synced_at = models.DateTimeField(null=True)
    next_at = models.DateTimeField(null=True)  # vazio lê assim que possível
    failures = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)
    gaps = models.JSONField(default=list)  # o que não pôde ser lido, em frases
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "external_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "provider", "external_id"], name="agenda_calendar_one_context"
            )
        ]

    def __str__(self):
        return self.name or self.external_id

    @property
    def is_stale(self) -> bool:
        return (self.synced_at or self.created_at) < timezone.now() - STALE


class Event(ContextScopedModel):
    """Compromisso escrito pelo dono ou copiado de um calendário externo, sem a descrição e sem os
    convidados. O copiado só muda no calendário de origem."""

    calendar = models.ForeignKey(
        Calendar, on_delete=models.CASCADE, null=True, blank=True, related_name="events"
    )
    external_id = models.CharField(max_length=1100, blank=True)
    uid = models.CharField(max_length=1100, blank=True)  # igual nas cópias de um mesmo convite
    url = models.CharField(max_length=2000, blank=True)
    title = models.CharField(max_length=200)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    location = models.CharField(max_length=300, blank=True)
    confirmed = models.BooleanField(default=True)
    all_day = models.BooleanField(default=False)
    busy = models.BooleanField(default=True)  # falso não ocupa o horário
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at", "ends_at"]
        indexes = [models.Index(fields=["owner", "starts_at"], name="agenda_start_idx")]
        constraints = [
            models.CheckConstraint(
                name="agenda_end_after_start", condition=Q(ends_at__gt=F("starts_at"))
            ),
            models.UniqueConstraint(fields=["calendar", "external_id"], name="agenda_event_unique"),
        ]

    def __str__(self):
        return self.title


def _open(prefix="") -> Q:
    """Contexto que não exige autorização formal, ou que já a tem."""
    needs, has = f"{prefix}requires_authorization", f"{prefix}authorization_reference"
    return Q(**{needs: False}) | ~Q(**{has: ""})


def calendars():
    return Calendar.objects.filter(_open("context__")).select_related("context")


def visible():
    """Cópia de contexto que perdeu a autorização não aparece em lugar nenhum."""
    return Event.objects.filter(Q(calendar=None) | _open("context__"))


def between(start, end):
    """Tudo o que ocupa algum momento do período, inclusive o que começou antes."""
    return visible().filter(starts_at__lt=end, ends_at__gt=start)
