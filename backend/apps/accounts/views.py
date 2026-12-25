from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts.models import Avatar
from apps.core.api import ScopedAPIView


class MeView(ScopedAPIView):
    def get(self, request):
        return Response({"email": request.user.email, "first_name": request.user.first_name})


class AvatarSerializer(serializers.ModelSerializer):
    class Meta:
        model = Avatar
        fields = ["color", "eyes", "accessory"]


class AvatarView(ScopedAPIView):
    """Só aparência: não pede o segundo fator de novo nem entra na auditoria."""

    def get(self, request):
        found = Avatar.objects.filter(owner_id=request.user.pk).first() or Avatar()
        return Response(AvatarSerializer(found).data)

    def patch(self, request):
        serializer = AvatarSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        found, _ = Avatar.objects.update_or_create(
            owner_id=request.user.pk, defaults=serializer.validated_data
        )
        return Response(AvatarSerializer(found).data)
