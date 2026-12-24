from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.agenda.models import Calendar
from apps.contexts.models import Context
from apps.core.api import RecentSecondFactor, ScopedAPIView
from apps.gcalendar import services, tasks
from apps.gcalendar.models import Connection, Submission


class SubmissionSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name")
    status_label = serializers.CharField(source="get_status_display")

    class Meta:
        model = Submission
        fields = [
            "id",
            "context",
            "calendar_name",
            "title",
            "starts_at",
            "status",
            "status_label",
            "error",
            "url",
            "created_at",
        ]


def _calendar(row: Calendar) -> dict:
    return {
        "id": row.pk,
        "name": str(row),
        "external_id": row.external_id,
        "context_name": row.context.name,
        "blocked": row.context.is_blocked,
        "can_write": row.can_write,
        "writable": row.role in services.WRITERS,
        "synced_at": row.synced_at,
        "stale": row.is_stale,
        "error": row.error,
        "gaps": row.gaps,
        "events": 0 if row.context.is_blocked else row.total,
    }


class GoogleView(ScopedAPIView):
    """Gravar a chave e mudar o que entra ou sai pedem segundo fator recente. Reduzir, não."""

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
        rows = services.mine(self.request.user.pk).select_related("context")
        recent = Submission.objects.select_related("context").order_by("-created_at")[:20]
        return Response(
            {
                "state": connection.state,
                "state_label": connection.get_state_display() or "Não configurado",
                "degraded": services.is_degraded(connection),
                "simulated": settings.AI_SIMULATED,
                "error": connection.error,
                "email": connection.email,
                "connected_at": connection.connected_at,
                "contexts": [
                    {"slug": c.slug, "name": c.name, "blocked": c.is_blocked}
                    for c in Context.objects.all()
                ],
                "calendars": [_calendar(row) for row in rows.annotate(total=Count("events"))],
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
        key = str(request.data.get("key", "")).strip()
        self.run(services.configure, self.connection(), key, request._request)
        return self.soon()

    def delete(self, request):
        connection = self.connection()
        if connection.key:
            services.disconnect(connection, request._request)
        return self.answer()


class RetryView(GoogleView):
    http_method_names = ["post"]

    def post(self, request):
        self.run(services.retry, self.connection())
        return self.soon()


class RefreshView(GoogleView):
    http_method_names = ["post"]
    free = ("POST",)

    def post(self, request):
        self.run(services.refresh, self.connection())
        return self.soon()


class CalendarListView(GoogleView):
    http_method_names = ["post"]

    def post(self, request):
        external_id = str(request.data.get("external_id", "")).strip()
        context = get_object_or_404(Context, slug=str(request.data.get("context", "")))
        self.run(services.add, self.connection(), external_id, context, request._request)
        return self.soon()


class CalendarView(GoogleView):
    http_method_names = ["patch", "delete"]

    def find(self, pk) -> Calendar:
        rows = services.mine(self.request.user.pk).select_related("context")
        return get_object_or_404(rows, pk=pk)

    def patch(self, request, pk):
        self.connection()  # espera a gravação em curso
        allowed = serializers.BooleanField().run_validation(request.data.get("can_write"))
        self.run(services.allow_write, self.find(pk), allowed, request._request)
        return self.answer()

    def delete(self, request, pk):
        self.connection()
        services.remove(self.find(pk), request._request)
        return self.answer()
