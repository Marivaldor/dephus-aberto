from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.contexts.models import Context
from apps.core.api import RecentSecondFactor, ScopedAPIView
from apps.github import services, tasks
from apps.github.models import Check, Connection, Item, Repository, Submission


class CheckSerializer(serializers.ModelSerializer):
    result_label = serializers.CharField(source="get_result_display")

    class Meta:
        model = Check
        fields = ["workflow", "branch", "result", "result_label", "url", "updated_at"]


class ItemSerializer(serializers.ModelSerializer):
    checks = CheckSerializer(many=True)

    class Meta:
        model = Item
        fields = [
            "id",
            "kind",
            "number",
            "title",
            "author",
            "labels",
            "mine",
            "assigned",
            "review",
            "draft",
            "url",
            "updated_at",
            "checks",
        ]


class SubmissionSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name")
    purpose = serializers.CharField(source="get_purpose_display")
    status_label = serializers.CharField(source="get_status_display")

    class Meta:
        model = Submission
        fields = [
            "id",
            "context",
            "repository_name",
            "purpose",
            "title",
            "status",
            "status_label",
            "error",
            "url",
            "created_at",
        ]


class GithubView(ScopedAPIView):
    """Gravar o token e mudar o que entra ou sai pedem segundo fator recente. Reduzir, não."""

    free = ("GET", "DELETE")

    def get_permissions(self):
        extra = [] if self.request.method in self.free else [RecentSecondFactor()]
        return [*super().get_permissions(), *extra]

    def connection(self, lock=True) -> Connection:
        rows = Connection.objects.all()
        found = (rows.select_for_update(of=["self"]) if lock else rows).first()
        return found or Connection(owner=self.request.user, state="")

    def _repository(self, row: Repository) -> dict:
        hidden = row.context.is_blocked
        items = [] if hidden else row.items.all()
        checks = [] if hidden else [c for c in row.checks.all() if not c.item_id]
        return {
            "id": row.pk,
            "name": row.name,
            "private": row.private,
            "url": f"https://github.com/{row.name}",
            "context": row.context.slug,
            "context_name": row.context.name,
            "blocked": hidden,
            "can_read_code": row.can_read_code,
            "can_write": row.can_write,
            "can_push": row.can_push,
            "branch": row.default_branch,
            "synced_at": row.synced_at,
            "reading": row.next_at is None and not hidden,
            "stale": services.is_stale(row),
            "error": row.error,
            "gaps": row.gaps,
            "issues": sum(i.kind == "issue" for i in items),
            "pulls": sum(i.kind == "pull" for i in items),
            "checks": CheckSerializer(checks, many=True).data,
        }

    def answer(self):
        connection = self.connection(lock=False)
        rows = Repository.objects.select_related("context").prefetch_related(
            "items", "checks__repository"
        )
        used = {row.github_id for row in rows}
        recent = Submission.objects.select_related("context").order_by("-created_at")[:20]
        return Response(
            {
                "state": connection.state,
                "state_label": connection.get_state_display() or "Não configurado",
                "degraded": services.is_degraded(connection),
                "simulated": settings.AI_SIMULATED,
                "error": connection.error,
                "login": connection.login,
                "connected_at": connection.connected_at,
                "listing": connection.listed_at is None,
                "available": [r for r in connection.available if r["id"] not in used],
                "contexts": [
                    {"slug": c.slug, "name": c.name, "blocked": c.is_blocked}
                    for c in Context.objects.all()
                ],
                "repositories": [self._repository(row) for row in rows],
                "submissions": SubmissionSerializer(recent, many=True).data,
            }
        )

    def run(self, action, *args):
        try:
            return action(*args)
        except services.Refused as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc

    def soon(self):
        owner_id = str(self.request.user.pk)
        transaction.on_commit(lambda: tasks.run.delay(owner_id))
        return self.answer()

    def get(self, request):
        return self.answer()

    def put(self, request):
        token = str(request.data.get("token", "")).strip()
        self.run(services.configure, self.connection(), token, request._request)
        return self.soon()

    def delete(self, request):
        connection = self.connection()
        if connection.token:
            services.disconnect(connection, request._request)
        return self.answer()


class RetryView(GithubView):
    http_method_names = ["post"]

    def post(self, request):
        self.run(services.retry, self.connection())
        return self.soon()


class RefreshView(GithubView):
    http_method_names = ["post"]
    free = ("POST",)

    def post(self, request):
        self.run(services.refresh, self.connection())
        return self.soon()


class RepositoryListView(GithubView):
    http_method_names = ["post"]

    def post(self, request):
        github_id = serializers.IntegerField().run_validation(request.data.get("id"))
        context = get_object_or_404(Context, slug=str(request.data.get("context", "")))
        self.run(services.add, self.connection(), github_id, context, request._request)
        return self.soon()


class RepositoryView(GithubView):
    http_method_names = ["get", "patch", "delete"]
    changes = {
        "can_read_code": services.allow_reading,
        "can_push": services.allow_push,
        "can_write": services.allow_write,
    }

    def find(self, pk) -> Repository:
        return get_object_or_404(Repository.objects.select_related("context"), pk=pk)

    def get(self, request, pk):
        row = self.find(pk)
        items = [] if row.context.is_blocked else row.items.select_related("repository")
        if items:
            items = items.prefetch_related("checks__repository")
            items = sorted(items, key=services.priority)
        return Response(ItemSerializer(items, many=True).data)

    def patch(self, request, pk):
        name = next((n for n in self.changes if n in request.data), "can_write")
        allowed = serializers.BooleanField().run_validation(request.data.get(name))
        self.run(self.changes[name], self.find(pk), allowed, request._request)
        return self.answer()

    def delete(self, request, pk):
        self.connection()  # espera a gravação em curso
        services.remove(self.find(pk), request._request)
        return self.answer()
