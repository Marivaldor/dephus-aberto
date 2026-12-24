from django.db import models
from django.db.models import Q

from apps.chat.models import Conversation, Message
from apps.contexts.models import Context
from apps.core.db import ContextScopedModel, OwnedModel
from apps.notifications.models import Notification
from apps.policy.models import ActionRequest


class State(models.TextChoices):
    CHECKING = "conferindo", "Conferindo o token"
    READY = "configurado", "Configurado, sem conta vinculada"
    LINKED = "conectado", "Conectado"
    BLOCKED = "suspenso", "Suspenso"  # só volta quando o dono pedir
    REVOKED = "revogado", "Desconectado"


class Connection(OwnedModel):
    """O bot do dono e a única conta do Telegram que ele atende."""

    token = models.TextField(blank=True)  # cifrado; também identifica a conexão vigente
    state = models.CharField(max_length=12, choices=State.choices, default=State.CHECKING)
    bot_username = models.CharField(max_length=64, blank=True)
    chat_id = models.BigIntegerField(null=True)
    account_name = models.CharField(max_length=160, blank=True)
    linked_at = models.DateTimeField(null=True)
    code_hash = models.CharField(max_length=64, blank=True)
    code_expires_at = models.DateTimeField(null=True)
    offset = models.BigIntegerField(default=0)  # próxima mensagem a ler
    failures = models.PositiveSmallIntegerField(default=0)
    retry_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)
    refused_count = models.PositiveIntegerField(default=0)  # mensagens de contas desconhecidas
    refused_at = models.DateTimeField(null=True)
    can_approve = models.BooleanField(default=False)
    context = models.ForeignKey(Context, on_delete=models.SET_NULL, null=True, related_name="+")
    conversation = models.ForeignKey(
        Conversation, on_delete=models.SET_NULL, null=True, related_name="+"
    )

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="telegram_one_per_owner")]

    def __str__(self):
        return self.state


class Permission(ContextScopedModel):
    """O que cada contexto pode enviar ao Telegram. Sem registro, só o aviso sem conteúdo."""

    notices = models.BooleanField(default=True)
    content = models.BooleanField(default=False)
    chat = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["context"], name="telegram_permission_one")]

    def __str__(self):
        return f"{self.notices} {self.content} {self.chat}"


class Purpose(models.TextChoices):
    NOTICE = "aviso", "Aviso"
    ACTION = "acao", "Pedido de aprovação"
    REPLY = "resposta", "Resposta do chat"


class Status(models.TextChoices):
    QUEUED = "na_fila", "Na fila"
    SENDING = "enviando", "Enviando"
    SENT = "enviada", "Enviada"
    # O Telegram não oferece chave de repetição: na dúvida, o Dephus não envia de novo.
    UNCERTAIN = "incerta", "Sem confirmação"
    FAILED = "falhou", "Falhou"
    CANCELLED = "cancelada", "Cancelada"


class Delivery(ContextScopedModel):
    """Um envio. Não guarda o texto: só o que foi enviado e em que situação ficou."""

    purpose = models.CharField(max_length=10, choices=Purpose.choices)
    group = models.UUIDField()  # avisos que saíram na mesma mensagem
    chat_id = models.BigIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    notification = models.ForeignKey(
        Notification, on_delete=models.CASCADE, null=True, related_name="+"
    )
    action = models.ForeignKey(ActionRequest, on_delete=models.CASCADE, null=True, related_name="+")
    reply = models.ForeignKey(Message, on_delete=models.CASCADE, null=True, related_name="+")
    fingerprint = models.CharField(max_length=64, blank=True)  # a versão da ação que foi mostrada
    follow = models.BooleanField(default=False)  # falta mostrar o desfecho na mesma mensagem
    message_id = models.BigIntegerField(null=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    retry_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    changed_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["owner", "status"], name="telegram_status_idx"),
            models.Index(fields=["owner", "group"], name="telegram_group_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["notification"],
                condition=Q(notification__isnull=False),
                name="telegram_notice_once",
            ),
            models.UniqueConstraint(
                fields=["reply"], condition=Q(reply__isnull=False), name="telegram_reply_once"
            ),
        ]

    def __str__(self):
        return f"{self.purpose}: {self.status}"
