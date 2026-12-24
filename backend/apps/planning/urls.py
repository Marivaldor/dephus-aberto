from django.urls import path

from apps.planning import views

urlpatterns = [
    path("contexts/<slug:slug>/plans", views.PlanListView.as_view()),
    path("contexts/<slug:slug>/plans/draft", views.ContextDraftsView.as_view()),
    path("plans/drafts/<uuid:pk>", views.DraftView.as_view()),
    path("plans/<uuid:pk>", views.PlanView.as_view()),
    path("plans/<uuid:pk>/versions/<int:number>", views.VersionView.as_view()),
    path("plans/<uuid:pk>/progress", views.ProgressView.as_view()),
    path("plans/<uuid:pk>/delay", views.DelayView.as_view()),
    path("plans/<uuid:pk>/tasks", views.TasksView.as_view()),
    path("plans/<uuid:pk>/blocks", views.BlocksView.as_view()),
]
