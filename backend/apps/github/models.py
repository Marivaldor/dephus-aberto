from django.db import models

from apps.core.db import ContextScopedModel, OwnedModel


class State(models.TextChoices):
    CHECKING = "conferindo", "Conferindo o token"
    CONNECTED = "conectado", "Conectado"
    BLOCKED = "suspenso", "Suspenso"  # só volta quando o dono pedir
    REVOKED = "revogado", "Desconectado"


class Connection(OwnedModel):
    """O token do dono e a conta do GitHub a que ele pertence."""

    token = models.TextField(blank=True)  # cifrado; também identifica a conexão vigente
    state = models.CharField(max_length=12, choices=State.choices, default=State.CHECKING)
    account_id = models.BigIntegerField(null=True)
    login = models.CharField(max_length=100, blank=True)
    # Repositórios que a conta alcança: [{"id", "name", "private"}]. Nada deles é lido até o dono
    # escolher o contexto de cada um.
    available = models.JSONField(default=list)
    listed_at = models.DateTimeField(null=True)  # vazio pede uma lista nova
    connected_at = models.DateTimeField(null=True)
    failures = models.PositiveSmallIntegerField(default=0)
    retry_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="github_one_per_owner")]

    def __str__(self):
        return self.state


class Repository(ContextScopedModel):
    """Um repositório pertence a um só contexto. Nasce só para leitura."""

    github_id = models.BigIntegerField()
    name = models.CharField(max_length=200)  # dono/repositório
    private = models.BooleanField(default=True)
    can_read_code = models.BooleanField(default=False)  # o chat abre arquivos
    can_write = models.BooleanField(default=False)  # issues e comentários
    can_push = models.BooleanField(default=False)  # ramos novos e pull requests
    default_branch = models.CharField(max_length=255, blank=True)
    since = models.DateTimeField(null=True)  # próxima leitura parte daqui; vazio lê tudo
    full_at = models.DateTimeField(null=True)  # última leitura completa das issues
    synced_at = models.DateTimeField(null=True)
    next_at = models.DateTimeField(null=True)  # vazio lê assim que possível
    failures = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)
    gaps = models.JSONField(default=list)  # o que não pôde ser lido, em frases
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "github_id"], name="github_one_context")
        ]

    def __str__(self):
        return self.name


class Kind(models.TextChoices):
    ISSUE = "issue", "Issue"
    PULL = "pull", "Pull request"


class Item(ContextScopedModel):
    """Issue ou pull request em aberto. Guarda o título, nunca o texto nem os comentários."""

    repository = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="items")
    kind = models.CharField(max_length=5, choices=Kind.choices)
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=300)
    author = models.CharField(max_length=100, blank=True)
    labels = models.JSONField(default=list)
    mine = models.BooleanField(default=False)  # aberto pelo dono
    assigned = models.BooleanField(default=False)  # atribuído ao dono
    review = models.BooleanField(default=False)  # espera a revisão do dono
    draft = models.BooleanField(default=False)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(fields=["repository", "number"], name="github_item_unique")
        ]

    def __str__(self):
        return f"#{self.number} {self.title}"

    @property
    def url(self) -> str:
        part = "pull" if self.kind == Kind.PULL else "issues"
        return f"https://github.com/{self.repository.name}/{part}/{self.number}"


class Result(models.TextChoices):
    RUNNING = "em_andamento", "Em andamento"
    PASSED = "passou", "Passou"
    FAILED = "falhou", "Falhou"
    OTHER = "outro", "Sem resultado"


class Check(ContextScopedModel):
    """Última execução de cada fluxo do GitHub Actions no ramo principal ou em um pull request."""

    repository = models.ForeignKey(Repository, on_delete=models.CASCADE, related_name="checks")
    item = models.ForeignKey(Item, on_delete=models.CASCADE, null=True, related_name="checks")
    run_id = models.BigIntegerField()
    workflow = models.CharField(max_length=200)
    branch = models.CharField(max_length=255)
    result = models.CharField(max_length=12, choices=Result.choices)
    updated_at = models.DateTimeField()

    class Meta:
        ordering = ["workflow"]

    def __str__(self):
        return f"{self.workflow} ({self.branch}): {self.result}"

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repository.name}/actions/runs/{self.run_id}"


class Purpose(models.TextChoices):
    ISSUE = "issue", "Nova issue"
    COMMENT = "comentario", "Comentário"
    BRANCH = "ramo", "Ramo com alterações"
    PULL = "pull", "Pull request"


class Status(models.TextChoices):
    QUEUED = "na_fila", "Na fila"
    SENDING = "enviando", "Enviando"
    VERIFYING = "conferindo", "Conferindo se chegou"
    SENT = "enviada", "Enviada"
    UNCERTAIN = "incerta", "Sem confirmação"
    FAILED = "falhou", "Falhou"
    CANCELLED = "cancelada", "Cancelada"


class Submission(ContextScopedModel):
    """Uma escrita já aprovada. O GitHub não aceita chave de repetição, então o texto leva uma
    marca invisível com o id deste registro, e a marca é procurada antes de qualquer repetição.
    Um ramo é procurado pelo nome, que só esta correção usa."""

    repository = models.ForeignKey(Repository, on_delete=models.SET_NULL, null=True)
    repository_name = models.CharField(max_length=200)
    purpose = models.CharField(max_length=10, choices=Purpose.choices)
    number = models.PositiveIntegerField(null=True)  # a issue comentada ou a criada
    title = models.CharField(max_length=300)
    body = models.TextField(blank=True)  # apagado quando o envio termina
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    reference = models.CharField(max_length=60, blank=True)  # a correção que gerou o envio
    attempts = models.PositiveSmallIntegerField(default=0)
    lookups = models.PositiveSmallIntegerField(default=0)  # vezes que a marca não foi encontrada
    retry_at = models.DateTimeField(null=True)
    sent_at = models.DateTimeField(null=True)  # início da última tentativa
    error = models.CharField(max_length=300, blank=True)
    url = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    changed_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["owner", "status"], name="github_status_idx")]

    def __str__(self):
        return f"{self.purpose}: {self.status}"

    @property
    def marker(self) -> str:
        return f"<!-- dephus:{self.pk} -->"
