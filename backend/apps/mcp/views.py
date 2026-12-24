from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.contexts.models import Context
from apps.core.api import RecentSecondFactor, ScopedAPIView
from apps.mcp import content, services, tasks
from apps.mcp.models import Call, Server, ServerTool


class CallSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name")
    status_label = serializers.CharField(source="get_status_display")

    class Meta:
        model = Call
        fields = [
            "id",
            "context",
            "server_name",
            "tool",
            "status",
            "status_label",
            "error",
            "result",
            "created_at",
        ]


def _tool(row: ServerTool) -> dict:
    return {
        "id": row.pk,
        "name": row.name,
        "title": row.title,
        "definition": content.explained(row.description, row.schema),
        "before": row.approved_text if row.changed else "",
        "read_only": row.read_only,
        "fingerprint": row.fingerprint,
        "problem": row.problem,
        "mode": row.mode,
        "changed": row.changed,
    }


def _server(row: Server) -> dict:
    return {
        "id": row.pk,
        "name": row.name,
        "url": row.url,
        "has_token": bool(row.token),
        "context_name": row.context.name,
        "blocked": row.context.is_blocked,
        "state": row.state,
        "state_label": row.get_state_display(),
        "failures": row.failures,
        "error": row.error,
        "gap": row.gap,
        "version": row.version,
        "checked_at": row.checked_at,
        "stale": row.is_stale,
        "tools": [_tool(tool) for tool in row.tools.all()],
    }


class McpView(ScopedAPIView):
    """O que amplia o acesso pede segundo fator recente. O que reduz, não."""

    free = ("GET", "DELETE")

    def get_permissions(self):
        extra = [] if self.request.method in self.free else [RecentSecondFactor()]
        return [*super().get_permissions(), *extra]

    def server(self, pk) -> Server:
        rows = Server.objects.select_for_update(of=["self"]).select_related("context")
        return get_object_or_404(rows, pk=pk)

    def answer(self):
        servers = Server.objects.select_related("context").prefetch_related("tools")
        calls = Call.objects.select_related("context").order_by("-created_at")[:20]
        return Response(
            {
                "simulated": settings.AI_SIMULATED,
                "contexts": [
                    {
                        "slug": c.slug,
                        "name": c.name,
                        "blocked": c.is_blocked,
                        "ready": c.chat_tools
                        and c.autonomy_level >= services.AutonomyLevel.COPILOT,
                    }
                    for c in Context.objects.all()
                ],
                "servers": [_server(row) for row in servers],
                "calls": CallSerializer(calls, many=True).data,
            }
        )

    def run(self, action, *args):
        try:
            return action(*args)
        except services.Refused as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc

    def text(self, name) -> str:
        return str(self.request.data.get(name) or "").strip()

    def soon(self):
        owner_id = str(self.request.user.pk)
        transaction.on_commit(lambda: tasks.run.delay(owner_id))
        return self.answer()

    def get(self, request):
        return self.answer()

    def post(self, request):
        context = get_object_or_404(Context, slug=self.text("context"))
        fields = [self.text(name) for name in ("name", "url", "token")]
        self.run(services.add, context, *fields, request._request)
        return self.soon()


class ServerView(McpView):
    http_method_names = ["patch", "delete"]

    def patch(self, request, pk):
        self.run(services.change_token, self.server(pk), self.text("token"), request._request)
        return self.soon()

    def delete(self, request, pk):
        services.remove(self.server(pk), request._request)
        return self.answer()


class RetryView(McpView):
    http_method_names = ["post"]

    def post(self, request, pk):
        services.check_again(self.server(pk))
        return self.soon()


class RefreshView(McpView):
    http_method_names = ["post"]
    free = ("POST",)

    def post(self, request, pk):
        self.run(services.refresh, self.server(pk))
        return self.soon()


class ToolView(McpView):
    http_method_names = ["patch", "delete"]

    def tool(self, pk) -> ServerTool:
        found = get_object_or_404(ServerTool, pk=pk)
        self.server(found.server_id)  # espera a leitura em curso
        return get_object_or_404(ServerTool.objects.select_related("server"), pk=pk)

    def patch(self, request, pk):
        seen = self.text("fingerprint")
        self.run(services.set_mode, self.tool(pk), self.text("mode"), seen, request._request)
        return self.answer()

    def delete(self, request, pk):
        """Desligar."""
        services.set_mode(self.tool(pk), "", "", request._request)
        return self.answer()
