from django.urls import path

from apps.agenda.views import ContextEventsView, EventDetailView, EventListView

urlpatterns = [
    path("events", EventListView.as_view()),
    path("contexts/<slug:slug>/events", ContextEventsView.as_view()),
    path("events/<uuid:pk>", EventDetailView.as_view()),
]
