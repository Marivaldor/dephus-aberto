from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import exceptions, serializers
from rest_framework.response import Response

from apps.agenda.models import Event, between
from apps.contexts.models import Context
from apps.core.api import ScopedAPIView

WINDOW = timedelta(days=60)


class EventSerializer(serializers.ModelSerializer):
    context = serializers.CharField(source="context.name", read_only=True)
    calendar = serializers.SerializerMethodField()  # nome do calendário externo, ou vazio

    class Meta:
        model = Event
        fields = [
            "id",
            "context",
            "calendar",
            "title",
            "starts_at",
            "ends_at",
            "location",
            "confirmed",
            "all_day",
            "busy",
            "url",
        ]
        read_only_fields = ["all_day", "busy", "url"]

    def get_calendar(self, event) -> str:
        return str(event.calendar) if event.calendar else ""

    def validate(self, data):
        start = data.get("starts_at", getattr(self.instance, "starts_at", None))
        end = data.get("ends_at", getattr(self.instance, "ends_at", None))
        if end <= start:
            raise serializers.ValidationError({"ends_at": ["O fim precisa ser depois do início."]})
        return data


class EventListView(ScopedAPIView):
    """Agenda de todos os contextos: um conflito pode envolver dois deles."""

    def get(self, request):
        today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        events = between(today, today + WINDOW).select_related("context", "calendar")
        return Response(EventSerializer(events, many=True).data)


class ContextEventsView(ScopedAPIView):
    def post(self, request, slug):
        context = get_object_or_404(Context, slug=slug)
        serializer = EventSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(owner=request.user, context=context)
        return Response(serializer.data, status=201)


class EventDetailView(ScopedAPIView):
    def find(self, pk) -> Event:
        event = get_object_or_404(Event, pk=pk)
        if event.calendar_id:
            raise exceptions.ValidationError(
                {"detail": "Este compromisso vem de um calendário externo. Mude-o por lá."}
            )
        return event

    def patch(self, request, pk):
        event = self.find(pk)
        serializer = EventSerializer(event, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        self.find(pk).delete()
        return Response(status=204)
