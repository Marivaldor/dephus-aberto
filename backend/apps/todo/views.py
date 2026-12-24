from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.core.db import activate_scope
from apps.todo.models import Task


class Changed(exceptions.APIException):
    status_code = 409
    default_code = "task_changed"
    default_detail = "A tarefa mudou em outro aparelho. Confira antes de repetir."


class TaskSerializer(serializers.ModelSerializer):
    done = serializers.BooleanField(required=False, write_only=True)
    # Só na criação. Um envio repetido pelo aparelho devolve a tarefa que já existe.
    client_id = serializers.UUIDField(required=False, write_only=True)
    # Só na alteração: o `updated_at` que o aparelho tinha.
    seen = serializers.DateTimeField(required=False, write_only=True)

    class Meta:
        model = Task
        fields = [
            "id",
            "title",
            "notes",
            "responsible",
            "due_date",
            "done",
            "done_at",
            "updated_at",
            "client_id",
            "seen",
        ]
        read_only_fields = ["done_at"]

    def validate(self, data):
        if "done" in data:
            data["done_at"] = timezone.now() if data.pop("done") else None
        return data


class TaskListView(ScopedAPIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.context = get_object_or_404(Context, slug=kwargs["slug"])
        activate_scope(request.user.pk, self.context.pk)

    def get(self, request, slug):
        open_tasks = Task.objects.filter(done_at=None)
        done = Task.objects.exclude(done_at=None).order_by("-done_at")[:30]
        return Response(TaskSerializer([*open_tasks, *done], many=True).data)

    def post(self, request, slug):
        serializer = TaskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        data.pop("seen", None)
        try:
            with transaction.atomic():
                serializer.save(owner=request.user, context=self.context)
        except IntegrityError:
            known = Task.objects.filter(client_id=data["client_id"]).first()
            if known is None:  # existe, mas em outro contexto
                raise Changed from None
            return Response(TaskSerializer(known).data)
        return Response(serializer.data, status=201)


class TaskDetailView(ScopedAPIView):
    def patch(self, request, pk):
        task = get_object_or_404(Task.objects.select_for_update(), pk=pk)
        serializer = TaskSerializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.validated_data.pop("client_id", None)
        seen = serializer.validated_data.pop("seen", None)
        if seen and seen != task.updated_at:
            raise Changed
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        get_object_or_404(Task, pk=pk).delete()
        return Response(status=204)
