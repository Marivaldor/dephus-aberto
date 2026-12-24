from datetime import timedelta

from django.db import models
from django.utils import timezone

from apps.core.db import ContextScopedModel, OwnedModel
from apps.knowledge.models import Document

STALE = timedelta(hours=2)


class State(models.TextChoices):
    CHECKING = "conferindo", "Conferindo o token"
    CONNECTED = "conectado", "Conectado"
    BLOCKED = "suspenso", "Suspenso"  # só volta quando o dono pedir
    REVOKED = "revogado", "Desconectado"


class Connection(OwnedModel):
    """O token de uma conexão interna do Notion. Ela só alcança as páginas liberadas para ela."""

    token = models.TextField(blank=True)  # cifrado; também identifica a conexão vigente
    workspace = models.CharField(max_length=200, blank=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.CHECKING)
    connected_at = models.DateTimeField(null=True)
    failures = models.PositiveSmallIntegerField(default=0)
    retry_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="notion_one_per_owner")]

    def __str__(self):
        return self.state


class Source(ContextScopedModel):
    """Página ou base escolhida pelo dono. Tudo o que está dentro dela vai para o mesmo contexto."""

    name = models.CharField(max_length=200, blank=True)
    can_write = models.BooleanField(default=False)
    use_in_chat = models.BooleanField(default=True)
    failures = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)
    synced_at = models.DateTimeField(null=True)  # última vez em que nada ficou por conferir
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "created_at"]

    def __str__(self):
        return self.name or "Página ainda não lida"

    @property
    def is_stale(self) -> bool:
        return (self.synced_at or self.created_at) < timezone.now() - STALE


class Kind(models.TextChoices):
    UNKNOWN = "", "Ainda não lida"
    PAGE = "pagina", "Página"
    BASE = "base", "Base de dados"


class Page(ContextScopedModel):
    """Uma página ou base da árvore. O texto fica em Arquivos, com a mesma busca e as mesmas
    regras."""

    source = models.ForeignKey(Source, on_delete=models.CASCADE, related_name="pages")
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, related_name="children")
    external_id = models.CharField(max_length=32)
    kind = models.CharField(max_length=6, choices=Kind.choices, blank=True)
    title = models.CharField(max_length=200, blank=True)
    url = models.CharField(max_length=2000, blank=True)
    data_source = models.CharField(max_length=32, blank=True)  # da base, quando há uma só
    document = models.OneToOneField(
        Document, on_delete=models.SET_NULL, null=True, related_name="notion_page"
    )
    listed = models.BooleanField(default=False)  # linha de uma base: quem avisa a mudança é ela
    checked_parent = models.CharField(max_length=60, blank=True)
    edited_at = models.DateTimeField(null=True)  # vazio lê o texto de novo
    read_at = models.DateTimeField(null=True)
    next_at = models.DateTimeField(null=True, default=timezone.now)  # vazio espera a base avisar
    gap = models.CharField(max_length=200, blank=True)  # o que não pôde ser lido

    class Meta:
        indexes = [models.Index(fields=["owner", "next_at"], name="notion_due_idx")]
        constraints = [
            models.UniqueConstraint(fields=["owner", "external_id"], name="notion_one_context")
        ]

    def __str__(self):
        return self.title


class Status(models.TextChoices):
    QUEUED = "na_fila", "Na fila"
    SENDING = "enviando", "Enviando"
    VERIFYING = "conferindo", "Conferindo se chegou"
    SENT = "enviada", "Criada no Notion"
    UNCERTAIN = "incerta", "Sem confirmação"
    FAILED = "falhou", "Falhou"
    CANCELLED = "cancelada", "Cancelada"


class Submission(ContextScopedModel):
    """Uma página já aprovada. A documentação do Notion não descreve uma chave de repetição, então
    o texto termina com uma referência, procurada antes de qualquer repetição."""

    source = models.ForeignKey(Source, on_delete=models.SET_NULL, null=True, related_name="+")
    source_name = models.CharField(max_length=200)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)  # apagado quando o envio termina
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    lookups = models.PositiveSmallIntegerField(default=0)  # vezes que não foi encontrada
    retry_at = models.DateTimeField(null=True)
    sent_at = models.DateTimeField(null=True)  # início da última tentativa
    error = models.CharField(max_length=300, blank=True)
    url = models.CharField(max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    changed_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["owner", "status"], name="notion_status_idx")]

    def __str__(self):
        return f"{self.title}: {self.status}"

    @property
    def marker(self) -> str:
        return f"dephus-{self.pk.hex}"
