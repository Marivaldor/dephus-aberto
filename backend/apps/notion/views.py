from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.contexts.models import Context
from apps.core.api import RecentSecondFactor, ScopedAPIView
from apps.notion import services, tasks
from apps.notion.models import Connection, Kind, Source, Submission


class SubmissionSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name")
    status_label = serializers.CharField(source="get_status_display")

    class Meta:
        model = Submission
        fields = [
            "id",
            "context",
            "source_name",
            "title",
            "status",
            "status_label",
            "error",
            "url",
            "created_at",
        ]


def _source(row: Source) -> dict:
    page = services.root(row)
    gaps = row.pages.exclude(gap="").values_list("gap").annotate(n=Count("pk")).order_by("-n")[:5]
    return {
        "id": row.pk,
        "name": str(row),
        "url": page.url if page else "",
        "context_name": row.context.name,
        "blocked": row.context.is_blocked,
        "can_write": row.can_write,
        "writable": bool(page and services.target(page)),
        "use_in_chat": row.use_in_chat,
        "synced_at": row.synced_at,
        "stale": row.is_stale,
        "error": row.error,
        "gaps": [text if n == 1 else f"{text} ({n} páginas)" for text, n in gaps],
        "pages": 0 if row.context.is_blocked else row.total,
    }


class NotionView(ScopedAPIView):
    """Gravar o token e mudar o que entra ou sai pedem segundo fator recente. Reduzir, não."""

    free = ("GET", "DELETE")

    def get_permissions(self):
        extra = [] if self.request.method in self.free else [RecentSecondFactor()]
        return [*super().get_permissions(), *extra]

    def connection(self, lock=True) -> Connection:
        rows = Connection.objects.all()
        found = (rows.select_for_update(of=["self"]) if lock else rows).first()
        return found or Connection(owner=self.request.user, state="")

    def answer(self):
        connection = self.connection(lock=False)
        texts = Count("pages", filter=~Q(pages__document=None) & ~Q(pages__kind=Kind.BASE))
        rows = Source.objects.select_related("context").annotate(total=texts)
        recent = Submission.objects.select_related("context").order_by("-created_at")[:20]
        return Response(
            {
                "state": connection.state,
                "state_label": connection.get_state_display() or "Não configurado",
                "degraded": services.is_degraded(connection),
                "simulated": settings.AI_SIMULATED,
                "error": connection.error,
                "workspace": connection.workspace,
                "connected_at": connection.connected_at,
                "contexts": [
                    {"slug": c.slug, "name": c.name, "blocked": c.is_blocked}
                    for c in Context.objects.all()
                ],
                "sources": [_source(row) for row in rows],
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


class RetryView(NotionView):
    http_method_names = ["post"]

    def post(self, request):
        self.run(services.retry, self.connection())
        return self.soon()


class RefreshView(NotionView):
    http_method_names = ["post"]
    free = ("POST",)

    def post(self, request):
        self.run(services.refresh, self.connection())
        return self.soon()


class SourceListView(NotionView):
    http_method_names = ["post"]

    def post(self, request):
        link = str(request.data.get("link", "")).strip()
        context = get_object_or_404(Context, slug=str(request.data.get("context", "")))
        self.run(services.add, self.connection(), link, context, request._request)
        return self.soon()


class SourceView(NotionView):
    http_method_names = ["patch", "delete"]

    def find(self, pk) -> Source:
        return get_object_or_404(Source.objects.select_related("context"), pk=pk)

    def patch(self, request, pk):
        self.connection()  # espera a gravação em curso
        source, boolean = self.find(pk), serializers.BooleanField()
        for field, change in (
            ("can_write", services.allow_write),
            ("use_in_chat", services.allow_chat),
        ):
            if field in request.data:
                allowed = boolean.run_validation(request.data[field])
                self.run(change, source, allowed, request._request)
        return self.answer()

    def delete(self, request, pk):
        self.connection()
        services.remove(self.find(pk), request._request)
        return self.answer()
