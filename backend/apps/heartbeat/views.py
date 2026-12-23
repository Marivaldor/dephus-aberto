from django.db import transaction
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api import ScopedAPIView
from apps.heartbeat import engine
from apps.heartbeat.collectors import COLLECTORS
from apps.heartbeat.models import CollectorRule, HeartbeatRun, Signal
from apps.heartbeat.tasks import collect
from apps.notifications.models import Notification
from apps.policy import gate
from apps.policy.models import ActionRequest, PolicyState, Status


class SignalSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name")
    outcome_label = serializers.CharField(source="get_outcome_display")
    reason = serializers.SerializerMethodField()

    class Meta:
        model = Signal
        fields = [
            "id",
            "context",
            "collector",
            "title",
            "detail",
            "score",
            "outcome",
            "outcome_label",
            "reason",
            "first_seen",
            "last_seen",
            "occurrences",
            "resolved_at",
        ]

    def get_reason(self, signal):
        decisions = signal.decisions.all()
        return decisions[0].reason if decisions else ""


class HeartbeatView(ScopedAPIView):
    def get(self, request):
        signals = Signal.objects.select_related("context").prefetch_related("decisions")
        run = HeartbeatRun.objects.first()
        return Response(
            {
                "last_run": run and {"created_at": run.created_at, "failures": run.failures},
                "open": SignalSerializer(signals.filter(resolved_at=None), many=True).data,
                "resolved": SignalSerializer(
                    signals.exclude(resolved_at=None).order_by("-resolved_at")[:20], many=True
                ).data,
                "collectors": [
                    {
                        "key": key,
                        "label": COLLECTORS[key].label,
                        "description": COLLECTORS[key].description,
                        "unit": COLLECTORS[key].unit,
                        "maximum": COLLECTORS[key].maximum,
                        "enabled": rule.enabled,
                        "threshold": rule.threshold,
                    }
                    for key, rule in engine.rules().items()
                ],
            }
        )

    def post(self, request):
        """Pede uma rodada agora. A medição acontece no worker."""
        if gate.is_stopped(request.user.pk):
            raise exceptions.ValidationError({"detail": "A parada geral está ativa."})
        owner_id = str(request.user.pk)
        transaction.on_commit(lambda: collect.delay(owner_id))
        return Response(status=202)


class StatusView(ScopedAPIView):
    """Contadores do menu, consultados com frequência pela interface."""

    def get(self, request):
        state = PolicyState.objects.filter(owner=request.user).first()
        return Response(
            {
                "unread": Notification.objects.filter(
                    delivered_at__isnull=False, read_at=None
                ).count(),
                "pending": ActionRequest.objects.filter(status=Status.PENDING).count(),
                "stopped_at": state and state.stopped_at,
            }
        )


class RuleSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(required=False)
    threshold = serializers.IntegerField(min_value=1, required=False)


class CollectorView(ScopedAPIView):
    def patch(self, request, key):
        collector = COLLECTORS.get(key)
        if collector is None:
            raise exceptions.NotFound()
        serializer = RuleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "threshold" in data:
            if collector.threshold is None:
                raise exceptions.ValidationError({"detail": "Esta verificação não tem limite."})
            if data["threshold"] > collector.maximum:
                raise exceptions.ValidationError(
                    {"threshold": [f"O máximo é {collector.maximum}."]}
                )
        rule = engine.rules()[key]
        CollectorRule.objects.update_or_create(
            owner=request.user,
            collector=key,
            defaults={"enabled": rule.enabled, "threshold": rule.threshold, **data},
        )
        record(
            "monitoramento.regra_alterada",
            request=request._request,
            user_id=request.user.pk,
            target=key,
            details=data,
        )
        return Response(status=204)
