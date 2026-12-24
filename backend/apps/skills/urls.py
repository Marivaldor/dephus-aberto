from django.urls import path

from apps.skills import views

urlpatterns = [
    path("contexts/<slug:slug>/skills", views.ContextSkillsView.as_view()),
    path("contexts/<slug:slug>/skills/import", views.ImportView.as_view()),
    path("skills/<uuid:pk>", views.SkillView.as_view()),
    path("skills/<uuid:pk>/disable", views.DisableView.as_view()),
    path("skills/versions/<uuid:pk>/activate", views.ActivateView.as_view()),
    path("skills/versions/<uuid:pk>/test", views.TestView.as_view()),
    path("skills/versions/<uuid:pk>/package", views.PackageView.as_view()),
]
