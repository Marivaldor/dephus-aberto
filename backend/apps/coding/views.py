from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.ai import costs
from apps.coding import checks, project, services, work
from apps.coding.models import Fix, Status, Workspace, visible
from apps.contexts.models import AutonomyLevel, Context
from apps.core.api import ScopedAPIView
from apps.core.db import activate_scope
from apps.github import code
from apps.github import services as github
from apps.github.models import Kind
from apps.github.views import SubmissionSerializer


class Conflict(exceptions.APIException):
    status_code = 409
    default_code = "fix_changed"


class FixSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.slug")
    status_label = serializers.CharField(source="get_status_display")

    class Meta:
        model = Fix
        fields = [
            "id",
            "context",
            "title",
            "source",
            "issue",
            "status",
            "status_label",
            "reason",
            "version",
            "created_at",
        ]


class StartSerializer(serializers.ModelSerializer):
    title = serializers.CharField(max_length=200, required=False, allow_blank=True)
    repository = serializers.UUIDField(required=False)
    issue = serializers.IntegerField(required=False, min_value=1)
    package = serializers.FileField(required=False)

    class Meta:
        model = Fix
        fields = ["title", "problem", "repository", "issue", "package", "budget_usd"]
        extra_kwargs = {"budget_usd": {"default": "0.50"}}

    def validate_package(self, value):
        if value.size > project.MAX_ZIP:
            raise serializers.ValidationError("O arquivo passa de 10 MB.")
        return value

    def validate(self, data):
        if bool(data.get("package")) == bool(data.get("repository")):
            raise serializers.ValidationError("Escolha um repositório ou envie um .zip.")
        if data.get("issue") and not data.get("repository"):
            raise serializers.ValidationError("Uma issue precisa de um repositório.")
        if not data.get("issue") and not (data.get("title") and data.get("problem")):
            raise serializers.ValidationError("Descreva o problema, ou escolha uma issue.")
        return data


def _detail(fix: Fix) -> dict:
    workspace = Workspace.objects.filter(fix=fix).first()
    files, changes = (workspace.files, workspace.changes) if workspace else ({}, {})
    text = services.patch(fix) if changes else ""
    review = fix.status == Status.REVIEW and bool(changes)
    repository = fix.repository
    pushable = review and repository is not None
    return {
        **FixSerializer(fix).data,
        "problem": fix.problem,
        "plan": fix.plan or None,
        "guidance": fix.guidance,
        "baseline": fix.baseline,
        "before": fix.before,
        "after": fix.after,
        "verdict": checks.verdict(fix.before, fix.after),
        "explanation": fix.explanation,
        "risks": fix.risks,
        "warnings": project.warnings(files, changes),
        "unresolved": workspace.feedback if workspace and review else "",
        "files": len(files),
        "skipped": workspace.skipped if workspace else [],
        "changed": sorted(changes),
        "diff": text[: project.MAX_DIFF],
        "diff_cut": len(text) > project.MAX_DIFF,
        "budget_usd": str(fix.budget_usd),
        "spent_usd": costs.total(fix.pk),
        "ai": work.destination(fix.context),
        "submissions": SubmissionSerializer(
            code.submissions(str(fix.pk)).select_related("context"), many=True
        ).data,
        "can": {
            "cancel": fix.status in (Status.ANALYZING, Status.EDITING),
            "analyze": fix.status == Status.STOPPED and not fix.plan,
            "edit": bool(fix.plan) and fix.status in (Status.PLAN, Status.REVIEW, Status.STOPPED),
            "push": pushable and not services.sent_branch(fix),
            "pull": pushable and bool(services.sent_branch(fix)) and not services.has_pull(fix),
        },
        "push_allowed": bool(repository and repository.can_push)
        and fix.context.autonomy_level >= AutonomyLevel.COPILOT,
    }


class FixesView(ScopedAPIView):
    def handle_exception(self, exc):
        if isinstance(exc, services.Changed):
            exc = Conflict(str(exc))
        elif isinstance(exc, services.Refused):
            exc = exceptions.ValidationError({"detail": str(exc)})
        return super().handle_exception(exc)

    def find(self, pk, lock: bool = True) -> Fix:
        """Restringe o restante da requisição ao contexto da correção. Trava para alterar."""
        found = visible()
        if lock:
            found = found.select_for_update(of=["self"])
        fix = get_object_or_404(found, pk=pk)
        activate_scope(self.request.user.pk, fix.context_id)
        return fix

    def answer(self, pk, status=200) -> Response:
        return Response(_detail(self.find(pk, lock=False)), status=status)

    def field(self, name: str, kind):
        return kind.run_validation(self.request.data.get(name, serializers.empty))


def _budget():
    limit = Fix._meta.get_field("budget_usd")
    return serializers.DecimalField(
        max_digits=6, decimal_places=2, validators=limit.validators, required=False
    )


class FixListView(FixesView):
    parser_classes = [JSONParser, MultiPartParser]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.context = get_object_or_404(Context, slug=kwargs["slug"])
        activate_scope(request.user.pk, self.context.pk)

    def get(self, request, slug):
        repositories = [] if self.context.is_blocked else github.repositories()
        return Response(
            {
                "allowed": not self.context.is_blocked,
                "ai": work.destination(self.context),
                "items": FixSerializer(visible()[:50], many=True).data,
                "repositories": [
                    {
                        "id": row.pk,
                        "name": row.name,
                        "issues": [
                            {"number": item.number, "title": item.title}
                            for item in row.items.filter(kind=Kind.ISSUE)[:100]
                        ],
                    }
                    for row in repositories
                ],
            }
        )

    def post(self, request, slug):
        serializer = StartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fix = services.create(self.context, serializer.validated_data, request._request)
        return self.answer(fix.pk, 201)


class FixView(FixesView):
    def get(self, request, pk):
        return self.answer(pk)

    def delete(self, request, pk):
        services.delete(self.find(pk), request._request)
        return Response(status=204)


class AnalyzeView(FixesView):
    def post(self, request, pk):
        services.analyze_again(self.find(pk), self.budget(), request._request)
        return self.answer(pk, 202)

    def budget(self):
        return self.field("budget_usd", _budget()) if "budget_usd" in self.request.data else None


class AuthorizeView(AnalyzeView):
    def post(self, request, pk):
        guidance = serializers.CharField(max_length=2000, allow_blank=True, default="")
        text = self.field("guidance", guidance)
        services.authorize(self.find(pk), text, self.budget(), request._request)
        return self.answer(pk, 202)


class CancelView(FixesView):
    def post(self, request, pk):
        services.cancel(self.find(pk), request._request)
        return self.answer(pk, 202)


class BranchView(FixesView):
    def post(self, request, pk):
        seen = self.field("version", serializers.IntegerField())
        message = self.field("message", serializers.CharField(max_length=300))
        services.propose_branch(self.find(pk), seen, message, request._request)
        return self.answer(pk, 202)


class PullView(FixesView):
    def post(self, request, pk):
        seen = self.field("version", serializers.IntegerField())
        title = self.field("title", serializers.CharField(max_length=200))
        services.propose_pull(self.find(pk), seen, title, request._request)
        return self.answer(pk, 202)


class PatchView(FixesView):
    def get(self, request, pk):
        fix = self.find(pk, lock=False)
        text = services.patch(fix) if Workspace.objects.filter(fix=fix).exists() else ""
        if not text:
            raise exceptions.NotFound("Ainda não há alterações.")
        response = HttpResponse(text, content_type="text/x-diff; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="correcao-{fix.pk.hex[:10]}.patch"'
        return response
