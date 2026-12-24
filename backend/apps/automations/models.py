from django.db import models

from apps.core.db import ContextScopedModel


class Automation(ContextScopedModel):
    """Fluxo do dono: um gatilho, condições e ações. Nasce sempre desligado."""

    name = models.CharField(max_length=120)
    # Formato conferido por `definition.Definition`, na gravação e de novo a cada execução.
    trigger = models.JSONField()
    conditions = models.JSONField(default=list)
    actions = models.JSONField()
    enabled = models.BooleanField(default=False)
    next_run_at = models.DateTimeField(null=True)  # só nos gatilhos por horário
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "created_at"]

    def __str__(self):
        return self.name


class RunStatus(models.TextChoices):
    DONE = "concluida", "Concluída"
    SKIPPED = "sem-acao", "Condição não atendida"
    RETRY = "nova-tentativa", "Falhou, vai tentar de novo"
    FAILED = "falhou", "Falhou"
    MISSED = "perdida", "Perdida"
    CANCELLED = "cancelada", "Cancelada"


class Run(ContextScopedModel):
    """Uma execução. É gravada na mesma transação dos efeitos: ou existem os dois, ou nenhum."""

    automation = models.ForeignKey(Automation, on_delete=models.CASCADE, related_name="runs")
    key = models.CharField(max_length=200)  # o fato que disparou: horário, situação ou compromisso
    cause = models.CharField(max_length=300, blank=True)  # o compromisso ou a situação, por extenso
    due_at = models.DateTimeField()
    status = models.CharField(max_length=16, choices=RunStatus.choices)
    attempts = models.PositiveSmallIntegerField(default=1)
    next_try_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField()
    lines = models.JSONField(default=list)  # o que foi feito, uma frase por item
    report = models.JSONField(default=list)  # [{"title": ..., "items": [...]}]

    class Meta:
        ordering = ["-finished_at"]
        constraints = [
            models.UniqueConstraint(fields=["automation", "key"], name="automation_run_once")
        ]
        indexes = [models.Index(fields=["owner", "-finished_at"], name="automation_run_idx")]

    def __str__(self):
        return self.key
