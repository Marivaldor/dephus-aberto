from django.urls import path

from apps.memory.views import (
    MemoryConfirmView,
    MemoryDetailView,
    MemoryExportView,
    MemoryImportView,
    MemoryListView,
)

urlpatterns = [
    path("contexts/<slug:slug>/memories", MemoryListView.as_view()),
    path("contexts/<slug:slug>/memories/export", MemoryExportView.as_view()),
    path("contexts/<slug:slug>/memories/import", MemoryImportView.as_view()),
    path("memories/<uuid:pk>", MemoryDetailView.as_view()),
    path("memories/<uuid:pk>/confirm", MemoryConfirmView.as_view()),
]
