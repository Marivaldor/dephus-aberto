from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.contexts.models import unblocked
from apps.core.db import ContextScopedModel


class Status(models.TextChoices):
    ANALYZING = "analisando", "Copiando e analisando"
    PLAN = "plano", "Plano para você autorizar"
    EDITING = "corrigindo", "Corrigindo na cópia"
    CANCELLING = "cancelando", "Interrupção solicitada"
    REVIEW = "revisao", "Alterações para você revisar"
    STOPPED = "parada", "Parada"


# Situações em que um processo está, ou deveria estar, trabalhando.
ACTIVE = [Status.ANALYZING, Status.EDITING, Status.CANCELLING]


class Fix(ContextScopedModel):
    """Uma correção: o problema, o plano, os testes antes e depois e o que o dono autorizou."""

    title = models.CharField(max_length=200)
    problem = models.TextField(max_length=10_000, blank=True)
    # De onde veio a cópia. Vazio quando o dono enviou um .zip.
    repository = models.ForeignKey(
        "github.Repository", on_delete=models.SET_NULL, null=True, related_name="+"
    )
    source = models.CharField(max_length=200)  # nome do repositório ou do arquivo
    issue = models.PositiveIntegerField(null=True)
    base = models.JSONField(default=dict)  # {"branch", "commit", "tree"} do GitHub
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ANALYZING)
    reason = models.CharField(max_length=300, blank=True)  # por que parou
    plan = models.JSONField(default=dict)
    guidance = models.TextField(max_length=2000, blank=True)  # pedido do dono ao autorizar
    baseline = models.JSONField(null=True)  # testes na cópia intacta
    before = models.JSONField(null=True)  # os mesmos testes da revisão, sem a correção
    after = models.JSONField(null=True)
    explanation = models.TextField(blank=True)
    risks = models.JSONField(default=list)
    rounds = models.PositiveSmallIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)  # muda a cada alteração da cópia
    budget_usd = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("0.50"),
        validators=[MinValueValidator(Decimal("0.05")), MaxValueValidator(Decimal(20))],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True)
    lease = models.UUIDField(null=True)  # o processo que está trabalhando agora
    worked_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "-created_at"], name="coding_recent_idx")]

    def __str__(self):
        return self.title


class Workspace(ContextScopedModel):
    """A cópia do projeto, separada para que as listas nunca a carreguem. `files` nunca muda
    depois de copiado; o que a IA propõe fica em `changes`."""

    fix = models.OneToOneField(Fix, on_delete=models.CASCADE, related_name="workspace")
    files = models.JSONField()  # {caminho: texto}
    modes = models.JSONField(default=dict)  # só os executáveis
    skipped = models.JSONField(default=list)  # [{"path", "reason"}]
    changes = models.JSONField(default=dict)  # {caminho: texto novo, ou null se apagado}
    feedback = models.TextField(blank=True)  # o que a rodada anterior deixou por resolver
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.fix_id)

    @property
    def current(self) -> dict[str, str]:
        return {k: v for k, v in {**self.files, **self.changes}.items() if v is not None}


def visible():
    """Correção de contexto que perdeu a autorização não aparece em lugar nenhum."""
    return Fix.objects.filter(unblocked("context__")).select_related("context", "repository")
