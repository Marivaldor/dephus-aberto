from rest_framework import serializers
from rest_framework.pagination import CursorPagination

from apps.audit.models import AuditEvent
from apps.core.api import ScopedAPIView


class AuditSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditEvent
        fields = ["id", "created_at", "action", "target", "context_id", "ip", "details"]


class AuditPagination(CursorPagination):
    page_size = 50
    ordering = ("-created_at", "-id")


class AuditListView(ScopedAPIView):
    def get(self, request):
        paginator = AuditPagination()
        page = paginator.paginate_queryset(AuditEvent.objects.all(), request, view=self)
        return paginator.get_paginated_response(AuditSerializer(page, many=True).data)
