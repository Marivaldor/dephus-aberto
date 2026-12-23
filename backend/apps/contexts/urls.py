from django.urls import path

from apps.contexts.views import ContextDetailView, ContextListView

urlpatterns = [
    path("contexts", ContextListView.as_view()),
    path("contexts/<slug:slug>", ContextDetailView.as_view()),
]
