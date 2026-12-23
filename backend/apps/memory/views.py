from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.core.db import activate_scope
from apps.memory import markdown, services
from apps.memory.models import MemoryItem, Origin, Status


class MemorySerializer(serializers.ModelSerializer):
    replaces = serializers.PrimaryKeyRelatedField(
        queryset=MemoryItem.objects.none(), required=False, allow_null=True, write_only=True
    )

    class Meta:
        model = MemoryItem
        fields = [
            "id",
            "kind",
            "text",
            "status",
            "inferred",
            "confidence",
            "importance",
            "valid_until",
            "origin",
            "origin_conversation",
            "conflicts_with",
            "replaced_by",
            "replaced_at",
            "replaces",
            "created_at",
        ]
        read_only_fields = [
            "status",
            "inferred",
            "confidence",
            "origin",
            "origin_conversation",
            "conflicts_with",
            "replaced_by",
            "replaced_at",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Avaliado por requisição: o isolamento do banco limita ao contexto atual.
        self.fields["replaces"].queryset = MemoryItem.objects.filter(status=Status.ACTIVE)

    def validate_text(self, value):
        value = services.clean(value)
        if len(value) < 3:
            raise serializers.ValidationError("Escreva a memória com pelo menos três letras.")
        return value


class MemoryView(ScopedAPIView):
    def context(self, slug) -> Context:
        context = get_object_or_404(Context, slug=slug)
        activate_scope(self.request.user.pk, context.pk)
        return context

    def item(self, pk) -> MemoryItem:
        found = get_object_or_404(MemoryItem, pk=pk)
        activate_scope(self.request.user.pk, found.context_id)
        return get_object_or_404(MemoryItem.objects.select_for_update(), pk=pk)

    def audit(self, action, context_id, target="", details=None):
        """O texto da memória nunca entra na auditoria, que não pode ser apagada."""
        record(
            action,
            request=self.request._request,
            user_id=self.request.user.pk,
            context_id=context_id,
            target=str(target),
            details=details,
        )


class MemoryListView(MemoryView):
    def get(self, request, slug):
        self.context(slug)
        items = MemoryItem.objects.all()
        if status := request.query_params.get("status"):
            items = items.filter(status=status)
        return Response(MemorySerializer(items, many=True).data)

    def post(self, request, slug):
        context = self.context(slug)
        serializer = MemorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        replaced = data.pop("replaces", None)
        if replaced is None and services.is_known(context.pk, data["text"]):
            raise serializers.ValidationError({"text": ["Esta memória já existe."]})
        item = MemoryItem(owner=request.user, context=context, origin=Origin.MANUAL, **data)
        services.activate(item, replacing=replaced)
        self.audit(
            "memoria.criada",
            context.pk,
            item.pk,
            {"substitui": str(replaced.pk)} if replaced else None,
        )
        return Response(MemorySerializer(item).data, status=201)


class MemoryDetailView(MemoryView):
    def patch(self, request, pk):
        item = self.item(pk)
        if item.status == Status.REPLACED:
            raise exceptions.ValidationError("Uma memória substituída não pode ser editada.")
        serializer = MemorySerializer(item, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.validated_data.pop("replaces", None)
        serializer.save()
        self.audit(
            "memoria.editada",
            item.context_id,
            item.pk,
            {"campos": sorted(serializer.validated_data)},
        )
        return Response(serializer.data)

    def delete(self, request, pk):
        item = self.item(pk)
        action = "memoria.recusada" if item.status == Status.PENDING else "memoria.excluida"
        self.audit(action, item.context_id, item.pk)
        services.forget(item)
        return Response(status=204)


class ConfirmSerializer(serializers.Serializer):
    replace = serializers.BooleanField(default=False)


class MemoryConfirmView(MemoryView):
    def post(self, request, pk):
        item = self.item(pk)
        if item.status != Status.PENDING:
            raise exceptions.ValidationError("Esta sugestão já foi resolvida.")
        serializer = ConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        replaced = item.conflicts_with if serializer.validated_data["replace"] else None
        services.activate(item, replacing=replaced)
        self.audit(
            "memoria.confirmada",
            item.context_id,
            item.pk,
            {"substitui": str(replaced.pk)} if replaced else None,
        )
        return Response(MemorySerializer(item).data)


class MemoryExportView(MemoryView):
    def get(self, request, slug):
        context = self.context(slug)
        items = list(MemoryItem.objects.filter(status=Status.ACTIVE))
        self.audit("memoria.exportada", context.pk, details={"itens": len(items)})
        response = HttpResponse(
            markdown.export(context, items), content_type="text/markdown; charset=utf-8"
        )
        name = f"MEMORY-{context.slug}-{timezone.localdate()}.md"
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        response["Cache-Control"] = "no-store"
        return response


class ImportSerializer(serializers.Serializer):
    content = serializers.CharField(max_length=500_000, trim_whitespace=False)
    selected = serializers.ListField(
        child=serializers.RegexField(r"^[0-9a-f]{64}$"), required=False, max_length=1000
    )


class MemoryImportView(MemoryView):
    """Sem `selected`, só compara. Com ele, grava os itens escolhidos."""

    def post(self, request, slug):
        context = self.context(slug)
        serializer = ImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        entries = markdown.compare(context, serializer.validated_data["content"])
        selected = serializer.validated_data.get("selected")
        if selected is not None:
            count = markdown.apply(context, entries, set(selected))
            self.audit("memoria.importada", context.pk, details={"itens": count})
            return Response({"imported": count})
        return Response(
            [
                {
                    "key": e.key,
                    "kind": e.kind,
                    "text": e.text,
                    "state": e.state,
                    "current_text": e.current.text if e.current else None,
                }
                for e in entries
            ]
        )
