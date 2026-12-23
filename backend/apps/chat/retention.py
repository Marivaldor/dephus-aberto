from datetime import timedelta

from django.utils import timezone

from apps.chat.models import ACTIVE, Conversation

CLEAN = "conversas.excluir_antigas"


def past_retention(context):
    """Conversas sem uso além do prazo do contexto. Sem prazo definido, nenhuma."""
    if not context.retention_days:
        return Conversation.objects.none()
    limit = timezone.now() - timedelta(days=context.retention_days)
    return (
        Conversation.objects.filter(context=context, updated_at__lt=limit)
        .exclude(messages__status__in=ACTIVE)
        .order_by("updated_at")
    )


def clean(context, arguments) -> str:
    """Confere o prazo de novo: uma conversa retomada depois da aprovação é mantida."""
    asked = arguments["conversas"]
    found = list(past_retention(context).filter(pk__in=asked).values_list("pk", flat=True))
    Conversation.objects.filter(pk__in=found).delete()
    kept = len(asked) - len(found)
    text = f"{len(found)} conversas excluídas." if len(found) != 1 else "1 conversa excluída."
    return text + (f" {kept} não se enquadravam mais e ficaram como estavam." if kept else "")
