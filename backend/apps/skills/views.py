from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import exceptions, serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.contexts.models import Context
from apps.core.api import RecentSecondFactor, ScopedAPIView
from apps.core.db import activate_scope
from apps.skills import manifest, package, services
from apps.skills.manifest import Invalid
from apps.skills.models import Skill, SkillVersion, Status
from apps.skills.templates import TEMPLATES


def _header(version: SkillVersion) -> dict:
    try:
        header = manifest.parse(version.document)[0]
    except Invalid as exc:
        return {"description": str(exc), "permissions": []}
    return {
        "description": header.description,
        "permissions": [{"key": p, "label": manifest.PERMISSIONS[p]} for p in header.permissions],
    }


class VersionSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display")

    class Meta:
        model = SkillVersion
        fields = [
            "id",
            "number",
            "status",
            "status_label",
            "report",
            "created_at",
            "document",
            "script",
            "tests",
        ]

    def to_representation(self, version):
        return super().to_representation(version) | _header(version)


class SkillSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.slug")
    active = serializers.IntegerField(source="active.number", default=None)

    class Meta:
        model = Skill
        fields = ["id", "context", "slug", "enabled", "active"]

    def to_representation(self, skill):
        latest = skill.versions.first()
        shown = skill.active or latest
        return super().to_representation(skill) | {
            **_header(shown),
            "latest": {"number": latest.number, "status": latest.status},
        }


class SaveSerializer(serializers.Serializer):
    document = serializers.CharField(max_length=manifest.MAX_DOCUMENT, trim_whitespace=False)
    script = serializers.CharField(
        max_length=manifest.MAX_SCRIPT, trim_whitespace=False, allow_blank=True, default=""
    )
    tests = serializers.JSONField(default=list)


class _ContextView(ScopedAPIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.context = get_object_or_404(Context, slug=kwargs["slug"])
        activate_scope(request.user.pk, self.context.pk)

    def store(self, **content) -> Response:
        try:
            version = services.save(self.context, **content, http=self.request._request)
        except Invalid as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc
        return Response({"id": version.skill_id, "version": version.pk}, status=201)


class ContextSkillsView(_ContextView):
    def get(self, request, slug):
        found = Skill.objects.select_related("active", "context")
        return Response(
            {
                "chat_tools": self.context.chat_tools,
                "items": SkillSerializer(found, many=True).data,
                "templates": TEMPLATES,
            }
        )

    def post(self, request, slug):
        """Cria a Skill ou, se o nome já existir, uma versão nova dela."""
        serializer = SaveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self.store(**serializer.validated_data)


class ImportView(_ContextView):
    parser_classes = [MultiPartParser]

    def post(self, request, slug):
        sent = request.FILES.get("file")
        if sent is None or sent.size > package.MAX_ZIP:
            limit = package.MAX_ZIP // 1024
            raise exceptions.ValidationError({"detail": f"Envie um pacote .zip de até {limit} KB."})
        try:
            content = package.load(sent.read())
        except Invalid as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc
        return self.store(**content)


def _skill(pk) -> Skill:
    # Só a Skill é travada: quem está no chat continua lendo.
    found = Skill.objects.select_for_update(of=["self"]).select_related("active", "context")
    return get_object_or_404(found, pk=pk)


class SkillView(ScopedAPIView):
    def get_permissions(self):
        extra = [RecentSecondFactor()] if self.request.method == "DELETE" else []
        return [*super().get_permissions(), *extra]

    def get(self, request, pk):
        skill = get_object_or_404(Skill.objects.select_related("active", "context"), pk=pk)
        return Response(
            SkillSerializer(skill).data
            | {"versions": VersionSerializer(skill.versions.all(), many=True).data}
        )

    def delete(self, request, pk):
        skill = _skill(pk)
        services.log("skill.excluida", skill, request._request)
        skill.delete()
        return Response(status=204)


class DisableView(ScopedAPIView):
    def post(self, request, pk):
        services.disable(_skill(pk), request._request)
        return Response(status=204)


class ActivateView(ScopedAPIView):
    """Ativar dá a um código acesso aos dados das permissões: pede o segundo fator."""

    permission_classes = [*ScopedAPIView.permission_classes, RecentSecondFactor]

    def post(self, request, pk):
        version = get_object_or_404(SkillVersion.objects.select_related("context"), pk=pk)
        version.skill = _skill(version.skill_id)
        try:
            services.activate(version, request._request)
        except Invalid as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc
        return Response(status=204)


class TestView(ScopedAPIView):
    def post(self, request, pk):
        version = get_object_or_404(SkillVersion, pk=pk, status=Status.REJECTED)
        version.status, version.report, version.queued_at = Status.TESTING, [], timezone.now()
        version.save()
        services.schedule(version)
        return Response(status=202)


class PackageView(ScopedAPIView):
    def get(self, request, pk):
        version = get_object_or_404(SkillVersion.objects.select_related("skill"), pk=pk)
        response = HttpResponse(package.dump(version), content_type="application/zip")
        name = f"{version.skill.slug}-v{version.number}.zip"
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        return response
