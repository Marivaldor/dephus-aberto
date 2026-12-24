from django.db import models

from apps.core.db import ContextScopedModel


class Plan(ContextScopedModel):
    """Objetivo dividido em etapas e atividades. O conteúdo fica nas versões."""

    title = models.CharField(max_length=160)
    version = models.PositiveIntegerField(default=1)  # a versão em uso
    # O que muda no dia a dia sem criar versão, sempre por identificador de atividade.
    progress = models.JSONField(default=dict)  # {atividade: "fazendo" ou "feita"}
    tasks = models.JSONField(default=dict)  # {atividade: tarefa criada}
    blocks = models.JSONField(default=dict)  # {atividade: [compromissos criados]}
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title


class PlanVersion(ContextScopedModel):
    """Uma versão nunca é alterada: mudar o plano cria outra."""

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    document = models.JSONField()  # formato conferido por `document.Document`
    reason = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["plan", "number"], name="planning_version_unique")
        ]

    def __str__(self):
        return f"{self.plan_id} v{self.number}"
