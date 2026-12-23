from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.api import ScopedAPIView
from apps.notifications.models import Notification, NotificationSettings
from apps.notifications.services import get_settings

PAGE = 100


class NotificationSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name", read_only=True)
    feedback = serializers.ChoiceField(choices=[1, -1], allow_null=True)

    class Meta:
        model = Notification
        fields = [
            "id",
            "context",
            "kind",
            "title",
            "body",
            "link",
            "critical",
            "hold",
            "batch",
            "delivered_at",
            "read_at",
            "feedback",
        ]
        read_only_fields = [f for f in fields if f != "feedback"]


class NotificationListView(ScopedAPIView):
    def get(self, request):
        items = Notification.objects.exclude(delivered_at=None).select_related("context")
        return Response(
            {
                "items": NotificationSerializer(items[:PAGE], many=True).data,
                "unread": items.filter(read_at=None).count(),
                "held": Notification.objects.filter(delivered_at=None).count(),
            }
        )


class NotificationReadView(ScopedAPIView):
    def post(self, request):
        items = Notification.objects.exclude(delivered_at=None)
        items.filter(read_at=None).update(read_at=timezone.now())
        return Response(status=204)


class NotificationDetailView(ScopedAPIView):
    def patch(self, request, pk):
        item = get_object_or_404(Notification.objects.exclude(delivered_at=None), pk=pk)
        serializer = NotificationSerializer(item, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(read_at=item.read_at or timezone.now())
        return Response(serializer.data)


class SettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationSettings
        fields = ["quiet_start", "quiet_end", "daily_limit"]


class NotificationSettingsView(ScopedAPIView):
    def get(self, request):
        return Response(SettingsSerializer(get_settings(request.user.pk)).data)

    def patch(self, request):
        settings = get_settings(request.user.pk)
        serializer = SettingsSerializer(settings, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        record(
            "avisos.configuracao_alterada",
            request=request._request,
            user_id=request.user.pk,
            details={k: str(v) for k, v in serializer.validated_data.items()},
        )
        return Response(serializer.data)
