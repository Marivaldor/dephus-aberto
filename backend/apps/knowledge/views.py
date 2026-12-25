from urllib.parse import quote

from django.conf import settings
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import exceptions, serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.core.db import activate_scope
from apps.knowledge import services
from apps.knowledge.models import Chunk, Document, DocumentFile, Status


class DocumentSerializer(serializers.ModelSerializer):
    context = serializers.SlugRelatedField(slug_field="slug", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    chunks = serializers.IntegerField(source="total", read_only=True)
    waiting = serializers.IntegerField(read_only=True)

    class Meta:
        model = Document
        fields = [
            "id",
            "context",
            "name",
            "kind",
            "size",
            "status",
            "status_label",
            "error",
            "pages",
            "empty_pages",
            "chunks",
            "waiting",
            "use_in_chat",
            "origin",
            "url",
            "created_at",
        ]
        read_only_fields = [f for f in fields if f != "use_in_chat"]


class ChunkSerializer(serializers.ModelSerializer):
    class Meta:
        model = Chunk
        fields = ["position", "page", "heading", "text"]


class FoundSerializer(serializers.Serializer):
    document = serializers.UUIDField(source="chunk.document_id")
    name = serializers.CharField(source="chunk.document.name")
    position = serializers.IntegerField(source="chunk.position")
    page = serializers.IntegerField(source="chunk.page")
    text = serializers.CharField(source="chunk.text")
    by_words = serializers.BooleanField()
    by_meaning = serializers.BooleanField()


def _documents():
    pending = ~Q(chunks__embedding_model=settings.EMBEDDING_MODEL)
    return Document.objects.select_related("context").annotate(
        total=Count("chunks"),
        waiting=Count("chunks", filter=pending & Q(chunks__isnull=False)),
    )


class ContextView(ScopedAPIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.context = get_object_or_404(Context, slug=kwargs["slug"])


class DocumentListView(ContextView):
    parser_classes = [MultiPartParser]

    def get(self, request, slug):
        used = services.used(request.user.pk)
        activate_scope(request.user.pk, self.context.pk)
        return Response(
            {
                "allowed": services.allowed(self.context),
                "used": used,
                "limit": settings.FILES_LIMIT,
                "copies": Document.objects.exclude(origin="").count(),
                "items": DocumentSerializer(_documents().filter(origin=""), many=True).data,
            }
        )

    def post(self, request, slug):
        sent = request.FILES.get("file")
        if sent is None:
            raise exceptions.ValidationError({"file": ["Escolha um arquivo."]})
        if sent.size > services.MAX_FILE:
            limit = services.MAX_FILE // 1024**2
            raise exceptions.ValidationError({"file": [f"O arquivo passa de {limit} MB."]})
        try:
            reuse = request.data.get("reuse") == "true"
            document = services.add(self.context, sent.name, sent.read(), reuse=reuse)
        except services.Refused as exc:
            raise exceptions.ValidationError({"file": [str(exc)]}) from exc
        return Response(DocumentSerializer(_documents().get(pk=document.pk)).data, status=201)


class SearchView(ContextView):
    def get(self, request, slug):
        activate_scope(request.user.pk, self.context.pk)
        found, meaning = services.search(self.context, request.query_params.get("q", ""))
        return Response({"meaning": meaning, "items": FoundSerializer(found, many=True).data})


class DocumentView(ScopedAPIView):
    def get(self, request, pk):
        document = get_object_or_404(_documents(), pk=pk)
        chunks = document.chunks.defer("embedding", "words")
        return Response(
            {**DocumentSerializer(document).data, "text": ChunkSerializer(chunks, many=True).data}
        )

    def patch(self, request, pk):
        serializer = DocumentSerializer(
            get_object_or_404(_documents(), pk=pk), data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def post(self, request, pk):
        """Tenta ler de novo um arquivo que falhou."""
        document = get_object_or_404(Document, pk=pk)
        retried = Document.objects.filter(pk=pk, status=Status.FAILED).update(
            status=Status.QUEUED, error="", attempts=0, changed_at=timezone.now()
        )
        if retried:
            services.schedule(document)
        return Response(status=202)

    def delete(self, request, pk):
        try:
            services.remove(get_object_or_404(Document, pk=pk), http=request._request)
        except services.Refused as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc
        return Response(status=204)


class DocumentFileView(ScopedAPIView):
    def get(self, request, pk):
        stored = get_object_or_404(DocumentFile.objects.select_related("document"), document_id=pk)
        # Sempre como anexo e sem tipo: o navegador nunca interpreta o conteúdo nesta origem.
        response = HttpResponse(bytes(stored.content), content_type="application/octet-stream")
        name = quote(stored.document.name + (".md" if stored.document.origin else ""))
        response["Content-Disposition"] = f"attachment; filename*=UTF-8''{name}"
        response["Cache-Control"] = "no-store"
        return response
