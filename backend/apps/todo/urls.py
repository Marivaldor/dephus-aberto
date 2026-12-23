from django.urls import path

from apps.todo.views import TaskDetailView, TaskListView

urlpatterns = [
    path("contexts/<slug:slug>/tasks", TaskListView.as_view()),
    path("tasks/<uuid:pk>", TaskDetailView.as_view()),
]
