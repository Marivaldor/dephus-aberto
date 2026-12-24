from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.api import RecentSecondFactor, ScopedAPIView
from apps.telegram import services
from apps.telegram.models import Connection, Delivery, Permission, State


class DeliverySerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name")
    purpose = serializers.CharField(source="get_purpose_display")
    status_label = serializers.CharField(source="get_status_display")

    class Meta:
        model = Delivery
        fields = ["id", "context", "purpose", "status", "status_label", "error", "created_at"]


class PermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Permission
        fields = ["notices", "content", "chat"]


class TelegramView(ScopedAPIView):
    """Gravar o token e mudar o que sai do Dephus pedem segundo fator recente. Desconectar, não."""

    def get_permissions(self):
        free = ("GET", "DELETE")
        extra = [] if self.request.method in free else [RecentSecondFactor()]
        return [*super().get_permissions(), *extra]

    def connection(self, lock=True) -> Connection:
        rows = Connection.objects.all()
        found = (rows.select_for_update(of=["self"]) if lock else rows).first()
        return found or Connection(owner=self.request.user, state="")

    def answer(self, **extra):
        connection, user = self.connection(lock=False), self.request.user
        rules = services.Rules(user.pk)
        degraded = bool(connection.token) and services.is_degraded(connection)
        contexts = [
            {
                "slug": context.slug,
                "name": context.name,
                "blocked": services.is_blocked(context),
                **{w: rules.allows(context.pk, w) for w in ("notices", "content", "chat")},
            }
            for context in rules.contexts.values()
        ]
        recent = Delivery.objects.select_related("context").order_by("-created_at")[:20]
        return Response(
            {
                "state": connection.state,
                "state_label": connection.get_state_display() or "Não configurado",
                "degraded": degraded,
                "simulated": settings.AI_SIMULATED,
                "running": services.seen_at(user.pk) is not None,
                "error": connection.error,
                "bot": connection.bot_username,
                "account": connection.account_name if connection.chat_id else "",
                "linked_at": connection.linked_at,
                "refused_count": connection.refused_count,
                "refused_at": connection.refused_at,
                "can_approve": connection.can_approve,
                "contexts": contexts,
                "deliveries": DeliverySerializer(recent, many=True).data,
                **extra,
            }
        )

    def run(self, action, *args):
        try:
            return action(*args)
        except services.Refused as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc

    def get(self, request):
        return self.answer()

    def put(self, request):
        token = str(request.data.get("token", "")).strip()
        self.connection()
        self.run(services.configure, request.user, token, request._request)
        return self.answer()

    def patch(self, request):
        allowed = serializers.BooleanField().run_validation(request.data.get("can_approve"))
        connection = self.connection()
        if connection.state != State.LINKED:
            raise exceptions.ValidationError({"detail": "Vincule sua conta antes."})
        connection.can_approve = allowed
        connection.save()
        record(
            "telegram.aprovacao_alterada",
            request=request._request,
            user_id=request.user.pk,
            details={"permitida": allowed},
        )
        return self.answer()

    def delete(self, request):
        if self.connection().token:
            services.disconnect(request.user, request._request)
        return self.answer()


class CodeView(TelegramView):
    http_method_names = ["post"]

    def post(self, request):
        connection = self.connection()
        code = self.run(services.create_code, connection, request._request)
        link = f"https://t.me/{connection.bot_username}?start={code}"
        return self.answer(code=code, link=link, expires_at=connection.code_expires_at)


class RetryView(TelegramView):
    http_method_names = ["post"]

    def post(self, request):
        self.run(services.retry, self.connection())
        return self.answer()


class ContextView(TelegramView):
    http_method_names = ["patch"]

    def patch(self, request, slug):
        context = get_object_or_404(Context, slug=slug)
        if services.is_blocked(context):
            raise exceptions.ValidationError(
                {"detail": "Este contexto exige autorização formal antes de enviar dados."}
            )
        saved = Permission.objects.filter(context=context).first()
        found = saved or services.default_permission(context)
        serializer = PermissionSerializer(found, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record(
            "telegram.contexto_alterado",
            request=request._request,
            user_id=request.user.pk,
            context_id=context.pk,
            details=dict(serializer.validated_data),
        )
        return self.answer()
