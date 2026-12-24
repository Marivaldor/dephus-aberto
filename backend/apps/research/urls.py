from django.urls import path

from apps.research import views

urlpatterns = [
    path("contexts/<slug:slug>/researches", views.ResearchListView.as_view()),
    path("researches/<uuid:pk>", views.ResearchDetailView.as_view()),
    path("researches/<uuid:pk>/approve", views.ApproveView.as_view()),
    path("researches/<uuid:pk>/pause", views.PauseView.as_view()),
    path("researches/<uuid:pk>/resume", views.ResumeView.as_view()),
    path("researches/<uuid:pk>/cancel", views.CancelView.as_view()),
    path("researches/<uuid:pk>/markdown", views.MarkdownView.as_view()),
]
