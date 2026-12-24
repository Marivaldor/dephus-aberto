import re
from urllib.parse import urlsplit

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.ai import costs
from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.core.db import activate_scope
from apps.planning.models import Plan
from apps.research import export, search, services
from apps.research.models import ACTIVE, RESUMABLE, Event, Research, Source, Status
from apps.research.prompts import MAX_SEARCHES

DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9-]{1,63}\.)+[a-z]{2,63}$")


def _domain(value: str) -> str:
    value = value.strip().lower().removeprefix("https://").removeprefix("http://").strip("/")
    if not DOMAIN.match(value):
        raise serializers.ValidationError(f"Endereço de site inválido: {value[:60]}")
    return value


def _link(value: str) -> str:
    host = urlsplit(value).hostname or ""
    if not DOMAIN.match(host):
        raise serializers.ValidationError("Indique páginas públicas, com endereço completo.")
    return value


class ResearchSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.slug", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    domains = serializers.ListField(
        child=serializers.CharField(max_length=260), max_length=20, required=False
    )
    links = serializers.ListField(
        child=serializers.URLField(max_length=2000), max_length=5, required=False
    )

    class Meta:
        model = Research
        fields = [
            "id",
            "context",
            "question",
            "scope",
            "domains",
            "links",
            "plan",
            "budget_usd",
            "minutes",
            "status",
            "status_label",
            "reason",
            "created_at",
            "started_at",
            "deadline_at",
            "finished_at",
        ]
        read_only_fields = [
            "status",
            "reason",
            "created_at",
            "started_at",
            "deadline_at",
            "finished_at",
        ]

    def validate_domains(self, value):
        return list(dict.fromkeys(_domain(item) for item in value))

    def validate_links(self, value):
        return list(dict.fromkeys(_link(item) for item in value))

    def to_representation(self, research):
        return super().to_representation(research) | {
            "spent_usd": costs.total(research.pk),
            "can": {
                "pause": research.status in (Status.QUEUED, Status.RUNNING),
                "resume": research.status in RESUMABLE,
                "cancel": research.status
                in {*ACTIVE, *RESUMABLE, Status.REVIEW} - {Status.CANCELLING, Status.PARTIAL},
            },
        }


class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = ["number", "url", "title", "published", "primary", "read", "retrieved_at"]


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = ["id", "text", "created_at"]


def _detail(research: Research) -> dict:
    return {
        **ResearchSerializer(research).data,
        "searches": research.searches,
        "findings": research.findings,
        "report": research.report,
        "sources": SourceSerializer(research.sources.defer("text"), many=True).data,
        "events": EventSerializer(research.events.all(), many=True).data,
    }


class ResearchView(ScopedAPIView):
    def handle_exception(self, exc):
        if isinstance(exc, services.Refused):
            exc = exceptions.ValidationError({"detail": str(exc)})
        return super().handle_exception(exc)

    def find(self, pk, lock: bool = True) -> Research:
        """Restringe o restante da requisição ao contexto da pesquisa. Trava para alterar."""
        found = Research.objects.select_related("context")
        if lock:
            found = found.select_for_update(of=["self"])
        research = get_object_or_404(found, pk=pk)
        activate_scope(self.request.user.pk, research.context_id)
        return research


class ResearchListView(ResearchView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.context = get_object_or_404(Context, slug=kwargs["slug"])
        activate_scope(request.user.pk, self.context.pk)

    def get(self, request, slug):
        recent = Research.objects.select_related("context")[:50]
        client = search.client(request.user.pk)
        activate_scope(request.user.pk, self.context.pk)
        state = "ausente" if client is None else "conectada" if client.external else "simulada"
        return Response(
            {
                "items": ResearchSerializer(recent, many=True).data,
                "search": state,
                "external_ai_allowed": self.context.external_ai_allowed,
                "plans": list(Plan.objects.values("id", "title")),
            }
        )

    def post(self, request, slug):
        serializer = ResearchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        research = services.create(self.context, serializer.validated_data, request._request)
        return Response(_detail(research), status=201)


class ResearchDetailView(ResearchView):
    def get(self, request, pk):
        return Response(_detail(self.find(pk, lock=False)))

    def delete(self, request, pk):
        research = self.find(pk)
        if research.status in ACTIVE:
            raise services.Refused("Cancele a pesquisa e espere a confirmação antes de excluir.")
        services.log("pesquisa.excluida", research, request._request)
        research.delete()
        return Response(status=204)


class ApproveSerializer(serializers.Serializer):
    searches = serializers.ListField(
        child=serializers.CharField(max_length=300), max_length=MAX_SEARCHES
    )


class ApproveView(ResearchView):
    def post(self, request, pk):
        serializer = ApproveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        research = self.find(pk)
        searches = list(dict.fromkeys(serializer.validated_data["searches"]))
        services.approve(research, searches, request._request)
        return Response(_detail(self.find(pk)))


class PauseView(ResearchView):
    def post(self, request, pk):
        services.pause(self.find(pk), request._request)
        return Response(_detail(self.find(pk)), status=202)


class CancelView(ResearchView):
    def post(self, request, pk):
        services.cancel(self.find(pk), request._request)
        return Response(_detail(self.find(pk)), status=202)


class ResumeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Research
        fields = ["budget_usd", "minutes"]
        extra_kwargs = {"budget_usd": {"required": False}, "minutes": {"required": False}}


class ResumeView(ResearchView):
    def post(self, request, pk):
        serializer = ResumeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        research = self.find(pk)
        services.resume(research, data.get("budget_usd"), data.get("minutes"), request._request)
        return Response(_detail(self.find(pk)), status=202)


class MarkdownView(ResearchView):
    def get(self, request, pk):
        research = self.find(pk, lock=False)
        if research.report is None:
            raise exceptions.NotFound("Esta pesquisa ainda não tem relatório.")
        response = HttpResponse(
            export.markdown(research), content_type="text/markdown; charset=utf-8"
        )
        response["Content-Disposition"] = f'attachment; filename="pesquisa-{research.pk}.md"'
        return response
