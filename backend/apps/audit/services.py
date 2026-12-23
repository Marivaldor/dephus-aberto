from allauth.core.internal.httpkit import get_client_ip

from apps.audit.models import AuditEvent


def record(action, *, request=None, user_id=None, context_id=None, target="", details=None):
    """Registra um evento. Nunca inclua senhas, códigos ou chaves em `details`."""
    ip = get_client_ip(request) if request is not None else None
    return AuditEvent.objects.create(
        action=action,
        user_id=user_id,
        context_id=context_id,
        target=target,
        ip=ip,
        details=details or {},
    )
