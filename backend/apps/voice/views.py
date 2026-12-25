from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.api import ScopedAPIView
from apps.core.db import data_scope
from apps.voice import services
from apps.voice.models import KeepDays, Preferences, Recording


class Busy(exceptions.APIException):
    status_code = 503
    default_code = "voice_unavailable"


class PreferencesSerializer(serializers.ModelSerializer):
    class Meta:
        model = Preferences
        fields = ["enabled", "read_aloud", "online_voices", "keep_days"]


class RecordingSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name")

    class Meta:
        model = Recording
        fields = ["id", "context", "kind", "seconds", "text", "created_at"]


class PreferencesView(ScopedAPIView):
    def answer(self, found: Preferences):
        options = [{"value": value, "label": label} for value, label in KeepDays.choices]
        return Response({**PreferencesSerializer(found).data, "keep_options": options})

    def get(self, request):
        return self.answer(services.preferences(request.user.pk))

    def patch(self, request):
        found = services.preferences(request.user.pk)
        serializer = PreferencesSerializer(found, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        found = serializer.save()
        removed = services.expire(request.user.pk)  # um prazo menor vale na hora
        record(
            "voz.preferencias",
            request=request._request,
            user_id=request.user.pk,
            details={**serializer.data, "gravacoes_apagadas": removed},
        )
        return self.answer(found)


class DictationView(ScopedAPIView):
    """Devolve o texto para revisão. Não envia nada ao chat nem a um modelo."""

    parser_classes = [MultiPartParser]

    def initial(self, request, *args, **kwargs):
        # Sem transação única: a transcrição demora, e o banco não pode esperar por ela.
        APIView.initial(self, request, *args, **kwargs)

    @transaction.non_atomic_requests
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def post(self, request, slug):
        with data_scope(request.user.pk):
            context = get_object_or_404(Context, slug=slug)
            if not services.preferences(request.user.pk).enabled:
                raise exceptions.ValidationError({"detail": "O ditado está desligado em Voz."})
        sent = request.FILES.get("audio")
        kind = (sent.content_type or "").partition(";")[0].strip().lower() if sent else ""
        if kind not in services.KINDS or not 0 < sent.size <= services.MAX_AUDIO:
            raise exceptions.ValidationError({"detail": "Envie um áudio de até 10 MB."})
        data = sent.read()
        try:
            text, seconds = services.transcribe(data)
        except services.Unusable as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc
        except services.Unavailable as exc:
            raise Busy(str(exc)) from exc
        with data_scope(request.user.pk, context.pk):
            context.refresh_from_db()  # as regras podem ter mudado durante a transcrição
            kept = services.keep(context, data, kind, text, seconds) if text else None
        return Response({"text": text, "seconds": seconds, "kept": kept is not None})


class RecordingListView(ScopedAPIView):
    def get(self, request):
        found = Recording.objects.select_related("context").defer("audio")[:200]
        return Response(RecordingSerializer(found, many=True).data)

    def delete(self, request):
        removed = Recording.objects.all().delete()[0]
        record(
            "voz.gravacoes_apagadas",
            request=request._request,
            user_id=request.user.pk,
            details={"quantidade": removed},
        )
        return Response(status=204)


class RecordingView(ScopedAPIView):
    def get(self, request, pk):
        found = get_object_or_404(Recording, pk=pk)
        response = HttpResponse(services.audio(found), content_type=found.kind)
        response["Cache-Control"] = "no-store"
        return response

    def delete(self, request, pk):
        found = get_object_or_404(Recording.objects.defer("audio"), pk=pk)
        context_id = found.context_id
        found.delete()
        record(
            "voz.gravacoes_apagadas",
            request=request._request,
            user_id=request.user.pk,
            context_id=context_id,
            target=str(pk),
            details={"quantidade": 1},
        )
        return Response(status=204)
