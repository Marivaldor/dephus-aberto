from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from apps.briefing import services
from apps.briefing.models import Briefing, BriefingItem, BriefingSettings, Section
from apps.core.api import ScopedAPIView


class SettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = BriefingSettings
        fields = ["enabled", "time", "work_start", "work_end"]

    def validate(self, data):
        start = data.get("work_start", self.instance.work_start)
        if data.get("work_end", self.instance.work_end) <= start:
            raise serializers.ValidationError({"work_end": ["O fim precisa ser depois do início."]})
        return data


class ItemSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name")

    class Meta:
        model = BriefingItem
        fields = ["id", "context", "nature", "title", "detail", "link", "related"]


class BriefingView(ScopedAPIView):
    def _answer(self, request):
        briefing = Briefing.objects.filter(date=timezone.localdate()).first()
        body = {"settings": SettingsSerializer(services.get_settings(request.user.pk)).data}
        if briefing is None:
            return Response({**body, "today": None})
        items = list(briefing.items.select_related("context"))
        sections = [
            {
                "key": key,
                "label": label,
                "items": ItemSerializer([i for i in items if i.section == key], many=True).data,
            }
            for key, label in Section.choices
        ]
        body["today"] = {
            "date": briefing.date,
            "generated_at": briefing.generated_at,
            "scheduled": briefing.scheduled_at is not None,
            "free": briefing.free,
            "sources": briefing.sources,
            "sections": [s for s in sections if s["items"]],
        }
        return Response(body)

    def get(self, request):
        return self._answer(request)

    def post(self, request):
        """Pedido do dono: funciona mesmo com a parada geral, porque só lê."""
        services.generate(request.user.pk)
        return self._answer(request)


class BriefingSettingsView(ScopedAPIView):
    def patch(self, request):
        preferences = services.get_settings(request.user.pk)
        serializer = SettingsSerializer(preferences, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(owner=request.user)
        return Response(serializer.data)
