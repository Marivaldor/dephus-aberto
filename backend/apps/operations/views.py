from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.core.db import activate_scope
from apps.operations import services
from apps.operations.readers import READERS
from apps.planning.models import Plan


class FilterSerializer(serializers.Serializer):
    days = serializers.IntegerField(min_value=1, max_value=90, default=7)
    context = serializers.SlugField(default="")
    kind = serializers.ChoiceField(list(READERS), default="")
    project = serializers.UUIDField(default="")
    state = serializers.CharField(max_length=20, default="")


class OperationsView(ScopedAPIView):
    def get(self, request):
        serializer = FilterSerializer(data={k: v for k, v in request.query_params.items() if v})
        serializer.is_valid(raise_exception=True)
        return Response(
            {
                "items": services.listing(**serializer.validated_data),
                "health": services.health(request.user.pk),
                "kinds": [{"key": k, "label": r.label} for k, r in READERS.items()],
                "contexts": list(Context.objects.values("slug", "name")),
                "projects": list(Plan.objects.values("id", "title")[:100]),
            }
        )


class OperationView(ScopedAPIView):
    def find(self, kind, pk, lock=False):
        row = services.find(kind, pk, lock)
        if row is None:
            raise exceptions.NotFound()
        activate_scope(self.request.user.pk, row.context_id)
        return row

    def get(self, request, kind, pk):
        return Response(services.detail(kind, self.find(kind, pk)))


class CommandView(OperationView):
    def post(self, request, kind, pk, command):
        run = services.COMMANDS.get((kind, command))
        if run is None:
            raise exceptions.NotFound()
        try:
            run(self.find(kind, pk, lock=True), request._request)
        except services.Refused as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc
        return Response(services.detail(kind, self.find(kind, pk)), status=202)
