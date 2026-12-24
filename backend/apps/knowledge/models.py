from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.db import models
from django.utils import timezone

from apps.core.db import ContextScopedModel


class VectorField(models.Field):
    """Coluna `vector` do pgvector. Aceita e devolve uma lista de números."""

    def __init__(self, *args, dimensions, **kwargs):
        self.dimensions = dimensions
        super().__init__(*args, **kwargs)

    def deconstruct(self):
        name, path, args, kwargs = super().deconstruct()
        return name, path, args, {**kwargs, "dimensions": self.dimensions}

    def db_type(self, connection):
        return f"vector({self.dimensions})"

    def get_prep_value(self, value):
        return value if value is None else "[" + ",".join(map(str, value)) + "]"

    def from_db_value(self, value, expression, connection):
        return value if value is None else [float(n) for n in value.strip("[]").split(",")]


class Status(models.TextChoices):
    QUEUED = "na_fila", "Na fila"
    READING = "lendo", "Lendo"
    READY = "pronto", "Pronto"
    FAILED = "falhou", "Não foi possível ler"


class Document(ContextScopedModel):
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=5)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    error = models.CharField(max_length=300, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    pages = models.PositiveIntegerField(null=True)
    empty_pages = models.PositiveIntegerField(default=0)
    use_in_chat = models.BooleanField(default=True)
    # Vazio é um arquivo enviado pelo dono. Os outros são cópias mantidas por uma integração.
    origin = models.CharField(max_length=20, blank=True)
    url = models.CharField(max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    changed_at = models.DateTimeField(default=timezone.now)  # última mudança de situação

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["context", "sha256"], name="knowledge_same_file")
        ]

    def __str__(self):
        return self.name


class DocumentFile(ContextScopedModel):
    """Conteúdo original, separado para que as listas nunca o carreguem."""

    document = models.OneToOneField(Document, on_delete=models.CASCADE, related_name="file")
    content = models.BinaryField()

    def __str__(self):
        return str(self.document_id)


class Chunk(ContextScopedModel):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="chunks")
    position = models.PositiveIntegerField()
    page = models.PositiveIntegerField(null=True)
    heading = models.CharField(max_length=200, blank=True)
    text = models.TextField()
    words = models.GeneratedField(
        expression=SearchVector("heading", "text", config="portuguese"),
        output_field=SearchVectorField(),
        db_persist=True,
    )
    embedding = VectorField(dimensions=settings.EMBEDDING_DIMENSIONS, null=True)
    embedding_model = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["position"]
        indexes = [GinIndex(fields=["words"], name="knowledge_words_idx")]
        constraints = [
            models.UniqueConstraint(fields=["document", "position"], name="knowledge_chunk_order")
        ]

    def __str__(self):
        return self.text[:60]
