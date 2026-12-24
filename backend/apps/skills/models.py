from django.db import models

from apps.core.db import ContextScopedModel


class Skill(ContextScopedModel):
    """Capacidade que o chat pode usar. Só a versão ativa roda, e só com a Skill ligada."""

    slug = models.CharField(max_length=40)
    enabled = models.BooleanField(default=False)
    active = models.ForeignKey(
        "SkillVersion", on_delete=models.SET_NULL, null=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["slug"]
        constraints = [models.UniqueConstraint(fields=["context", "slug"], name="skills_slug")]

    def __str__(self):
        return self.slug


class Status(models.TextChoices):
    TESTING = "testando", "Em teste"
    APPROVED = "aprovada", "Testes aprovados"
    REJECTED = "reprovada", "Testes reprovados"


class SkillVersion(ContextScopedModel):
    """O conteúdo nunca muda: toda edição cria outra versão. Só o resultado dos testes muda."""

    skill = models.ForeignKey(Skill, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    document = models.TextField()  # o SKILL.md
    script = models.TextField(blank=True)
    tests = models.JSONField(default=list)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.TESTING)
    report = models.JSONField(default=list)
    queued_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["skill", "number"], name="skills_number")]

    def __str__(self):
        return f"versão {self.number}"
