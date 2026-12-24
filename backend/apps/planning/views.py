import uuid

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.core.db import activate_scope
from apps.planning import drafts, forecast, services
from apps.planning.document import Invalid, parse
from apps.planning.models import Plan
from apps.planning.tasks import write_draft
from apps.policy import gate


class Conflict(exceptions.APIException):
    status_code = 409
    default_detail = "O plano ou a agenda mudou desde que você abriu a tela. Confira de novo."
    default_code = "plan_changed"


class PlanningView(ScopedAPIView):
    def handle_exception(self, exc):
        if isinstance(exc, Invalid):
            exc = exceptions.ValidationError({"detail": str(exc)})
        elif isinstance(exc, services.Changed):
            exc = Conflict()
        return super().handle_exception(exc)

    def body(self, kind, **options) -> dict:
        serializer = kind(data=self.request.data, **options)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def plan(self, pk) -> Plan:
        """Trava o plano e restringe o restante da requisição ao contexto dele."""
        found = Plan.objects.select_for_update(of=["self"]).select_related("context")
        plan = get_object_or_404(found, pk=pk)
        activate_scope(self.request.user.pk, plan.context_id)
        return plan


def _summary(plan: Plan) -> dict:
    items = services.current(plan).items
    finished = services.done(plan)
    return {
        "id": plan.pk,
        "context": plan.context.slug,
        "title": plan.title,
        "version": plan.version,
        "updated_at": plan.updated_at,
        "items": len(items),
        "done": sum(item.id in finished for item in items),
        "due": max((item.due for item in items if item.due), default=None),
    }


def _detail(plan: Plan) -> dict:
    document = services.current(plan)
    tasks = services.linked(plan)
    status = services.progress(plan, tasks)
    finished = {key for key, value in status.items() if value == services.DONE}
    return {
        **_summary(plan),
        "document": document.dump(),
        "progress": status,
        "tasks": list(tasks),
        "problems": forecast.problems(document, finished, timezone.localdate()),
        "versions": list(plan.versions.values("number", "reason", "created_at")),
    }


class PlanSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=160)
    document = serializers.JSONField()


class PlanListView(PlanningView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.context = get_object_or_404(Context, slug=kwargs["slug"])
        activate_scope(request.user.pk, self.context.pk)

    def get(self, request, slug):
        return Response([_summary(p) for p in Plan.objects.select_related("context")[:100]])

    def post(self, request, slug):
        data = self.body(PlanSerializer)
        plan = services.create(self.context, data["title"], data["document"], request._request)
        return Response(_detail(plan), status=201)


class UpdateSerializer(PlanSerializer):
    version = serializers.IntegerField()
    reason = serializers.CharField(max_length=200, default="Edição")


class PlanView(PlanningView):
    def get(self, request, pk):
        return Response(_detail(self.plan(pk)))

    def put(self, request, pk):
        plan, data = self.plan(pk), self.body(UpdateSerializer)
        plan.title = data["title"]
        document = parse(data["document"])
        services.save(plan, data["version"], document, data["reason"], request._request)
        plan.save()
        return Response(_detail(plan))

    def delete(self, request, pk):
        services.delete(self.plan(pk), request._request)
        return Response(status=204)


class VersionView(PlanningView):
    def get(self, request, pk, number):
        version = get_object_or_404(self.plan(pk).versions, number=number)
        return Response({"number": number, "document": version.document})


class ProgressSerializer(serializers.Serializer):
    item = serializers.CharField(max_length=40)
    status = serializers.ChoiceField(["a-fazer", "fazendo", services.DONE])


class ProgressView(PlanningView):
    def post(self, request, pk):
        plan, data = self.plan(pk), self.body(ProgressSerializer)
        services.set_progress(plan, data["item"], data["status"])
        return Response(_detail(plan))


class DelaySerializer(serializers.Serializer):
    version = serializers.IntegerField()
    target = serializers.CharField(max_length=40)
    workdays = serializers.IntegerField(min_value=1, max_value=260)
    # Ausente, só mostra a proposta. Presente, aplica as mudanças escolhidas.
    apply = serializers.ListField(
        child=serializers.CharField(max_length=40), max_length=200, required=False
    )


class DelayView(PlanningView):
    def post(self, request, pk):
        plan, data = self.plan(pk), self.body(DelaySerializer)
        target, workdays = data["target"], data["workdays"]
        if "apply" in data:
            chosen = data["apply"]
            services.apply_delay(plan, data["version"], target, workdays, chosen, request._request)
            return Response(_detail(plan))
        if plan.version != data["version"]:
            raise services.Changed
        found = forecast.delay(services.current(plan), services.done(plan), target, workdays)
        return Response(
            {
                "changes": found.changes,
                "unknown": found.unknown,
                "finish": {"from": found.finish[0], "to": found.finish[1]},
            }
        )


class TasksSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    items = serializers.ListField(child=serializers.CharField(max_length=40), max_length=200)


class TasksView(PlanningView):
    def post(self, request, pk):
        plan, data = self.plan(pk), self.body(TasksSerializer)
        services.create_tasks(plan, data["version"], data["items"], request._request)
        return Response(_detail(plan))


class BlockSerializer(serializers.Serializer):
    id = serializers.CharField(max_length=40)
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()


class BlocksSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    blocks = BlockSerializer(many=True, allow_empty=False)


class BlocksView(PlanningView):
    def get(self, request, pk):
        return Response(services.propose_blocks(self.plan(pk)))

    def post(self, request, pk):
        plan, data = self.plan(pk), self.body(BlocksSerializer)
        count = services.create_blocks(plan, data["version"], data["blocks"], request._request)
        return Response({"created": count}, status=201)


class DraftSerializer(serializers.Serializer):
    text = serializers.CharField(min_length=10, max_length=drafts.MAX_TEXT)


class ContextDraftsView(PlanningView):
    def post(self, request, slug):
        context = get_object_or_404(Context, slug=slug)
        text = self.body(DraftSerializer)["text"]
        if gate.is_stopped(request.user.pk):
            raise Invalid("A parada geral está ativa.")
        ids = str(request.user.pk), str(context.pk), str(uuid.uuid4())
        drafts.save(ids[0], ids[2], status="pendente", text=text)
        transaction.on_commit(lambda: write_draft.delay(*ids))
        return Response({"id": ids[2]}, status=202)


class DraftView(PlanningView):
    def get(self, request, pk):
        state = drafts.load(request.user.pk, pk)
        if state is None:
            raise exceptions.NotFound("O rascunho expirou. Peça de novo.")
        return Response({k: v for k, v in state.items() if k != "text"})
