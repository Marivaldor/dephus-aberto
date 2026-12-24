from django.urls import path

from apps.github import views

urlpatterns = [
    path("github", views.GithubView.as_view()),
    path("github/retry", views.RetryView.as_view()),
    path("github/refresh", views.RefreshView.as_view()),
    path("github/repositories", views.RepositoryListView.as_view()),
    path("github/repositories/<uuid:pk>", views.RepositoryView.as_view()),
]
