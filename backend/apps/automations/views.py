import uuid

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.automations import drafts, services
from apps.automations.definition import Invalid, Schedule, of, parse
from apps.automations.measures import MEASURES
from apps.automations.models import Automation, Run, RunStatus
from apps.automations.reports import REPORTS
from apps.automations.tasks import write_draft
from apps.automations.templates import TEMPLATES
from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.heartbeat.collectors import COLLECTORS
from apps.policy import gate


def _definition(data, context):
    try:
        return parse(data, context.slug)
    except Invalid as exc:
        raise exceptions.ValidationError({"detail": str(exc)}) from exc


def _describe(automation: Automation) -> dict:
    try:
        definition = of(automation)
    except Invalid:
        return {"trigger_text": "Formato de uma versão anterior. Edite para usar.", "next": []}
    trigger = definition.trigger
    show = automation.enabled and isinstance(trigger, Schedule)
    following = [automation.next_run_at] if show else []
    if show:
        following += services.schedule.upcoming(trigger, automation.next_run_at, 2)
    return {"trigger_text": trigger.describe(), "next": following}


class AutomationSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.slug")
    context_name = serializers.CharField(source="context.name")

    class Meta:
        model = Automation
        fields = ["id", "context", "context_name", "name", "trigger", "conditions", "actions"]

    def to_representation(self, automation):
        last = automation.runs.first()
        return {
            **super().to_representation(automation),
            "enabled": automation.enabled,
            **_describe(automation),
            "last_run": last and RunSerializer(last).data,
        }


class RunSerializer(serializers.ModelSerializer):
    automation_name = serializers.CharField(source="automation.name")
    context_name = serializers.CharField(source="automation.context.name")
    status_label = serializers.CharField(source="get_status_display")

    class Meta:
        model = Run
        fields = [
            "id",
            "automation",
            "automation_name",
            "context_name",
            "cause",
            "due_at",
            "finished_at",
            "status",
            "status_label",
            "attempts",
            "next_try_at",
            "lines",
            "report",
        ]


def _options() -> dict:
    return {
        "templates": TEMPLATES,
        "situations": [
            {"key": key, "label": c.label, "system": c.system} for key, c in COLLECTORS.items()
        ],
        "reports": [
            {"key": key, "label": r.label, "description": r.description, "system": r.system}
            for key, r in REPORTS.items()
        ],
        "measures": [{"key": key, "label": label} for key, (label, _) in MEASURES.items()],
    }


class AutomationListView(ScopedAPIView):
    def get(self, request):
        found = Automation.objects.select_related("context")
        runs = Run.objects.select_related("automation__context")[:30]
        return Response(
            {
                "automations": AutomationSerializer(found, many=True).data,
                "runs": RunSerializer(runs, many=True).data,
                "options": _options(),
            }
        )


class ContextAutomationsView(ScopedAPIView):
    def post(self, request, slug):
        context = get_object_or_404(Context, slug=slug)
        definition = _definition(request.data, context)
        automation = Automation.objects.create(
            owner=request.user, context=context, **definition.model_dump()
        )
        services.log("automacao.criada", automation, request._request)
        return Response(AutomationSerializer(automation).data, status=201)


class SimulationView(ScopedAPIView):
    def post(self, request, slug):
        context = get_object_or_404(Context, slug=slug)
        return Response(services.simulate(context, _definition(request.data, context)))


class _LockedView(ScopedAPIView):
    def find(self, pk) -> Automation:
        # A trava espera uma execução em curso terminar antes de mudar ou excluir.
        found = Automation.objects.select_for_update(of=["self"]).select_related("context")
        return get_object_or_404(found, pk=pk)


class AutomationView(_LockedView):
    def put(self, request, pk):
        automation = self.find(pk)
        for name, value in _definition(request.data, automation.context).model_dump().items():
            setattr(automation, name, value)
        automation.save()
        services.cancel_retries(automation.runs.all(), "Cancelada porque a automação mudou.")
        services.set_enabled(automation, automation.enabled)
        services.log("automacao.alterada", automation, request._request)
        return Response(AutomationSerializer(automation).data)

    def delete(self, request, pk):
        automation = self.find(pk)
        services.withdraw(automation)
        services.log("automacao.excluida", automation, request._request)
        automation.delete()
        return Response(status=204)


class SwitchSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()


class SwitchView(_LockedView):
    """Liga ou pausa."""

    def post(self, request, pk):
        serializer = SwitchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        automation, enabled = self.find(pk), serializer.validated_data["enabled"]
        try:
            services.set_enabled(automation, enabled)
        except Invalid as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc
        services.log(
            "automacao.ligada" if enabled else "automacao.pausada", automation, request._request
        )
        return Response(AutomationSerializer(automation).data)


class RunView(ScopedAPIView):
    def get(self, request, pk):
        found = Run.objects.select_related("automation__context")
        return Response(RunSerializer(get_object_or_404(found, pk=pk)).data)

    def delete(self, request, pk):
        """Desiste da nova tentativa de uma execução que falhou."""
        run = get_object_or_404(Run.objects.select_for_update(), pk=pk)
        if run.status != RunStatus.RETRY:
            raise exceptions.ValidationError({"detail": "Esta execução já terminou."})
        services.cancel_retries(Run.objects.filter(pk=pk), "Cancelada por você.")
        return Response(status=204)


class DraftSerializer(serializers.Serializer):
    text = serializers.CharField(min_length=10, max_length=drafts.MAX_TEXT)


class ContextDraftsView(ScopedAPIView):
    def post(self, request, slug):
        context = get_object_or_404(Context, slug=slug)
        serializer = DraftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if gate.is_stopped(request.user.pk):
            raise exceptions.ValidationError({"detail": "A parada geral está ativa."})
        owner_id, draft_id = str(request.user.pk), str(uuid.uuid4())
        drafts.save(owner_id, draft_id, status="pendente", text=serializer.validated_data["text"])
        context_id = str(context.pk)
        transaction.on_commit(lambda: write_draft.delay(owner_id, context_id, draft_id))
        return Response({"id": draft_id}, status=202)


class DraftView(ScopedAPIView):
    def get(self, request, pk):
        state = drafts.load(request.user.pk, pk)
        if state is None:
            raise exceptions.NotFound("O rascunho expirou. Peça de novo.")
        return Response({k: v for k, v in state.items() if k != "text"})
