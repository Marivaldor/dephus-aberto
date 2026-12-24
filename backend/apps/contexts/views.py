from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.api import RecentSecondFactor, ScopedAPIView


class ContextSerializer(serializers.ModelSerializer):
    autonomy_label = serializers.CharField(source="get_autonomy_level_display", read_only=True)

    class Meta:
        model = Context
        fields = [
            "slug",
            "name",
            "autonomy_level",
            "autonomy_label",
            "external_ai_allowed",
            "requires_authorization",
            "authorization_reference",
            "suggest_memories",
            "chat_tools",
            "retention_days",
            "updated_at",
        ]
        read_only_fields = ["slug", "requires_authorization", "updated_at"]
        extra_kwargs = {"retention_days": {"min_value": 1, "max_value": 3650}}

    def validate(self, attrs):
        def value(field):
            return attrs.get(field, getattr(self.instance, field))

        if (
            self.instance.requires_authorization
            and value("external_ai_allowed")
            and not value("authorization_reference").strip()
        ):
            raise serializers.ValidationError(
                {"authorization_reference": "Informe a autorização formal que permite IA externa."}
            )
        return attrs


class ContextListView(ScopedAPIView):
    def get(self, request):
        return Response(ContextSerializer(Context.objects.all(), many=True).data)


class ContextDetailView(ScopedAPIView):
    permission_classes = [*ScopedAPIView.permission_classes, RecentSecondFactor]

    def get(self, request, slug):
        return Response(ContextSerializer(get_object_or_404(Context, slug=slug)).data)

    def patch(self, request, slug):
        context = get_object_or_404(Context.objects.select_for_update(), slug=slug)
        serializer = ContextSerializer(context, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changes = {
            field: {"de": getattr(context, field), "para": new}
            for field, new in serializer.validated_data.items()
            if getattr(context, field) != new
        }
        if changes:
            serializer.save()
            record(
                "contexto.alterado",
                request=request._request,
                user_id=request.user.pk,
                context_id=context.pk,
                target=context.slug,
                details=changes,
            )
        return Response(serializer.data)
