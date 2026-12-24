from django.urls import path

from apps.knowledge.views import DocumentFileView, DocumentListView, DocumentView, SearchView

urlpatterns = [
    path("contexts/<slug:slug>/documents", DocumentListView.as_view()),
    path("contexts/<slug:slug>/documents/search", SearchView.as_view()),
    path("documents/<uuid:pk>", DocumentView.as_view()),
    path("documents/<uuid:pk>/file", DocumentFileView.as_view()),
]
