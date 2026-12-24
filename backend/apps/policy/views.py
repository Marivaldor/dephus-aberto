from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.api import RecentSecondFactor, ScopedAPIView
from apps.core.db import data_scope
from apps.policy import gate, tools
from apps.policy.models import ActionRequest, PolicyState, Status, ToolAuthorization


class ActionSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name")
    status_label = serializers.CharField(source="get_status_display")
    tool_label = serializers.SerializerMethodField()
    destructive = serializers.SerializerMethodField()
    external = serializers.SerializerMethodField()

    class Meta:
        model = ActionRequest
        fields = [
            "id",
            "context",
            "tool",
            "tool_label",
            "destructive",
            "external",
            "summary",
            "preview",
            "fingerprint",
            "status",
            "status_label",
            "automatic",
            "expires_at",
            "finished_at",
            "result",
            "created_at",
        ]

    def get_tool_label(self, action):
        return tools.get(action.tool).label

    def get_destructive(self, action):
        return tools.get(action.tool).destructive

    def get_external(self, action):
        return tools.get(action.tool).external


class ActionListView(ScopedAPIView):
    def get(self, request):
        actions = ActionRequest.objects.select_related("context")
        pending = actions.filter(status=Status.PENDING)
        history = actions.exclude(status=Status.PENDING)[:50]
        return Response(
            {
                "pending": ActionSerializer(pending, many=True).data,
                "history": ActionSerializer(history, many=True).data,
            }
        )


class DecisionView(ScopedAPIView):
    approve = False

    def post(self, request, pk):
        action = get_object_or_404(
            ActionRequest.objects.select_for_update(of=["self"]).select_related("context"), pk=pk
        )
        try:
            if self.approve:
                recent = RecentSecondFactor()
                if tools.get(action.tool).destructive and not recent.has_permission(request, self):
                    self.permission_denied(request, message=recent.message, code=recent.code)
                gate.approve(action, str(request.data.get("fingerprint", "")), request._request)
            else:
                gate.reject(action, request._request)
        except gate.Refused as cause:
            raise exceptions.ValidationError({"detail": str(cause)}) from cause
        return Response(ActionSerializer(action).data)


class StopView(ScopedAPIView):
    """Parar é imediato. Retomar pede o segundo fator."""

    def get_permissions(self):
        extra = [RecentSecondFactor()] if self.request.method == "DELETE" else []
        return [*super().get_permissions(), *extra]

    def initial(self, request, *args, **kwargs):
        # Sem transação única por requisição: cada passo abre o próprio escopo.
        APIView.initial(self, request, *args, **kwargs)

    def get(self, request):
        with data_scope(request.user.pk):
            state = PolicyState.objects.filter(owner=request.user).first()
        return Response({"stopped_at": state and state.stopped_at})

    @transaction.non_atomic_requests
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def post(self, request):
        # Transações separadas: a parada vale antes de mexer na fila.
        with data_scope(request.user.pk):
            gate.stop(request.user.pk, request._request)
        with data_scope(request.user.pk):
            gate.cancel_queue(request.user.pk)
        return Response(status=204)

    def delete(self, request):
        with data_scope(request.user.pk):
            gate.resume(request.user.pk, request._request)
        return Response(status=204)


class AuthorizationSerializer(serializers.Serializer):
    context = serializers.SlugField()
    tool = serializers.CharField()
    allowed = serializers.BooleanField()


class AuthorizationView(ScopedAPIView):
    permission_classes = [*ScopedAPIView.permission_classes, RecentSecondFactor]

    def get(self, request):
        granted = set(ToolAuthorization.objects.values_list("context_id", "tool"))
        contexts = Context.objects.all()
        return Response(
            [
                {
                    "tool": tool.key,
                    "label": tool.label,
                    "description": tool.description,
                    "destructive": tool.destructive,
                    "external": tool.external,
                    "contexts": [
                        {
                            "slug": c.slug,
                            "name": c.name,
                            "autonomy_level": c.autonomy_level,
                            "allowed": (c.pk, tool.key) in granted,
                        }
                        for c in contexts
                    ],
                }
                for tool in tools.all_tools()
            ]
        )

    def put(self, request):
        serializer = AuthorizationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        context = get_object_or_404(Context, slug=data["context"])
        tool = next((t for t in tools.all_tools() if t.key == data["tool"]), None)
        if tool is None:
            raise exceptions.NotFound()
        if tool.always_asks and data["allowed"]:
            raise exceptions.ValidationError({"detail": "Esta ação sempre pede sua aprovação."})
        if data["allowed"]:
            ToolAuthorization.objects.get_or_create(
                owner=request.user, context=context, tool=tool.key
            )
        else:
            ToolAuthorization.objects.filter(context=context, tool=tool.key).delete()
        record(
            "autorizacao.concedida" if data["allowed"] else "autorizacao.retirada",
            request=request._request,
            user_id=request.user.pk,
            context_id=context.pk,
            target=tool.key,
        )
        return Response(status=204)
