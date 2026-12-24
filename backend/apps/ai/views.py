from decimal import Decimal

from django.db.models import Count, Sum
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.ai import catalog, chatgpt, costs
from apps.ai.errors import AIError
from apps.ai.models import AISettings, Budget, ChatGPTConnection, ProviderCredential
from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.api import RecentSecondFactor, ScopedAPIView
from apps.core.crypto import encrypt


def _model_key(value: str) -> str:
    if value and value not in catalog.models():
        raise serializers.ValidationError("Modelo desconhecido.")
    return value


class SettingsSerializer(serializers.ModelSerializer):
    primary_model = serializers.CharField(allow_blank=True, validators=[_model_key])
    fallback_model = serializers.CharField(allow_blank=True, validators=[_model_key])

    class Meta:
        model = AISettings
        fields = ["primary_model", "fallback_model", "monthly_limit_usd"]


class BudgetSerializer(serializers.ModelSerializer):
    class Meta:
        model = Budget
        fields = ["agent", "task", "monthly_limit_usd"]
        validators = []  # repetir o mesmo agente e tarefa substitui o teto anterior


class ProtectedView(ScopedAPIView):
    """Chaves, modelo e tetos: toda alteração pede o segundo fator recente."""

    permission_classes = [*ScopedAPIView.permission_classes, RecentSecondFactor]

    def audit(self, action, target="", details=None):
        record(
            action,
            request=self.request._request,
            user_id=self.request.user.pk,
            target=target,
            details=details,
        )


class AIOverviewView(ProtectedView):
    def get(self, request):
        settings = costs.get_settings(request.user.pk)
        configured = set(ProviderCredential.objects.values_list("provider", flat=True))
        if chatgpt.enabled() and ChatGPTConnection.objects.exclude(refresh_token="").exists():
            configured.add(chatgpt.SLUG)
        names = {str(pk): name for pk, name in Context.objects.values_list("pk", "name")}

        def grouped(*fields):
            return list(
                costs.month_usage()
                .values(*fields)
                .annotate(cost_usd=Sum("cost_usd"), calls=Count("id"))
                .order_by("-cost_usd")
            )

        return Response(
            {
                "settings": SettingsSerializer(settings).data,
                "providers": [
                    {
                        "slug": p.slug,
                        "name": p.name,
                        "key_url": p.key_url,
                        "note": p.note,
                        "external": p.external,
                        "configured": not p.external or p.slug in configured,
                    }
                    for p in catalog.providers().values()
                ],
                "models": [
                    {
                        "key": m.key,
                        "label": m.label,
                        "provider": m.provider,
                        "input_price": m.input_price,
                        "output_price": m.output_price,
                    }
                    for m in catalog.models().values()
                ],
                "budgets": BudgetSerializer(Budget.objects.all(), many=True).data,
                "spent_usd": costs.spent(),
                "by_task": grouped("agent", "task"),
                "by_model": grouped("model"),
                "by_context": [
                    {**row, "context": names.get(str(row.pop("context_id")), "Excluído")}
                    for row in grouped("context_id")
                ],
            }
        )

    def patch(self, request):
        settings = costs.get_settings(request.user.pk)
        serializer = SettingsSerializer(settings, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changes = {
            field: {"de": _plain(getattr(settings, field)), "para": _plain(new)}
            for field, new in serializer.validated_data.items()
            if getattr(settings, field) != new
        }
        if changes:
            serializer.save(owner=request.user)
            self.audit("ia.configuracao_alterada", details=changes)
        return Response(serializer.data)


def _plain(value):
    return str(value) if isinstance(value, Decimal) else value


class CredentialSerializer(serializers.Serializer):
    api_key = serializers.RegexField(r"^[\x21-\x7e]{8,500}$", write_only=True)


class ProviderView(ProtectedView):
    def _provider(self, slug):
        provider = catalog.providers().get(slug)
        if provider is None or not provider.external or slug == chatgpt.SLUG:
            raise exceptions.NotFound()
        return provider

    def put(self, request, slug):
        provider = self._provider(slug)
        serializer = CredentialSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ProviderCredential.objects.update_or_create(
            owner=request.user,
            provider=provider.slug,
            defaults={"api_key": encrypt(serializer.validated_data["api_key"])},
        )
        self.audit("ia.chave_gravada", target=provider.slug)
        return Response(status=204)

    def delete(self, request, slug):
        provider = self._provider(slug)
        if ProviderCredential.objects.filter(provider=provider.slug).delete()[0]:
            self.audit("ia.chave_removida", target=provider.slug)
        return Response(status=204)


class ChatGPTSerializer(serializers.Serializer):
    host_id = serializers.CharField(max_length=60)
    client_id = serializers.RegexField(r"^[\x21-\x7e]{1,200}$")
    nonce = serializers.CharField(max_length=200)
    scope = serializers.CharField(max_length=1000)
    access_token = serializers.RegexField(r"^[\x21-\x7e]{8,20000}$")
    refresh_token = serializers.RegexField(r"^[\x21-\x7e]{8,20000}$")
    id_token = serializers.RegexField(r"^[\x21-\x7e]{8,20000}$")
    expires_in = serializers.IntegerField(min_value=0, default=3600)


class ChatGPTView(ProtectedView):
    """Conexão com o plano do ChatGPT. Os tokens entram e nunca voltam."""

    def _connection(self, request):
        if not chatgpt.enabled():
            raise exceptions.NotFound()
        found = chatgpt.get_connection(request.user.pk)
        return ChatGPTConnection.objects.select_for_update().get(pk=found.pk)

    def _state(self, connection, **extra):
        return Response(
            {
                "connected": bool(connection.refresh_token),
                "email": connection.email,
                "host_id": connection.host_id,
                "client_id": connection.client_id,
                "model": connection.model,
                "models": connection.available_models,
                **extra,
            }
        )

    def get(self, request):
        return self._state(self._connection(request))

    def post(self, request):
        connection = self._connection(request)
        serializer = ChatGPTSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            chatgpt.connect(connection, serializer.validated_data)
        except AIError as exc:
            raise exceptions.ValidationError({"detail": exc.message}) from None
        connection.save()
        self.audit("ia.chatgpt_conectado", target=chatgpt.SLUG)
        return self._state(connection)

    def patch(self, request):
        connection = self._connection(request)
        model = request.data.get("model")
        if model is None:
            return self._update_models(request)
        if model not in [m["slug"] for m in connection.available_models]:
            raise exceptions.ValidationError({"detail": "Modelo desconhecido."})
        connection.model = model
        connection.save()
        self.audit("ia.chatgpt_modelo", target=model)
        return self._state(connection)

    def _update_models(self, request):
        # Não lança erro: isso desfaria a gravação de um token recém-renovado.
        notice = ""
        try:
            connection = chatgpt.ensure_fresh(request.user.pk)
            chatgpt.update_models(connection)
            connection.save()
        except AIError as exc:
            notice = exc.message
        return self._state(self._connection(request), notice=notice)

    def delete(self, request):
        connection = self._connection(request)
        confirmed = chatgpt.disconnect(connection)
        self.audit("ia.chatgpt_desconectado", target=chatgpt.SLUG, details={"revogado": confirmed})
        return self._state(connection, revoked=confirmed)


class BudgetsView(ProtectedView):
    def put(self, request):
        serializer = BudgetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        Budget.objects.update_or_create(
            owner=request.user,
            agent=data["agent"],
            task=data.get("task", ""),
            defaults={"monthly_limit_usd": data["monthly_limit_usd"]},
        )
        self.audit(
            "ia.teto_definido",
            target=f"{data['agent']}/{data.get('task', '')}".rstrip("/"),
            details={"limite_usd": str(data["monthly_limit_usd"])},
        )
        return Response(status=204)

    def delete(self, request):
        agent = request.query_params.get("agent", "")
        task = request.query_params.get("task", "")
        if Budget.objects.filter(agent=agent, task=task).delete()[0]:
            self.audit("ia.teto_removido", target=f"{agent}/{task}".rstrip("/"))
        return Response(status=204)
