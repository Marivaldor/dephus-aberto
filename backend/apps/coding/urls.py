from django.urls import path

from apps.coding import views

urlpatterns = [
    path("contexts/<slug:slug>/fixes", views.FixListView.as_view()),
    path("fixes/<uuid:pk>", views.FixView.as_view()),
    path("fixes/<uuid:pk>/analyze", views.AnalyzeView.as_view()),
    path("fixes/<uuid:pk>/authorize", views.AuthorizeView.as_view()),
    path("fixes/<uuid:pk>/cancel", views.CancelView.as_view()),
    path("fixes/<uuid:pk>/branch", views.BranchView.as_view()),
    path("fixes/<uuid:pk>/pull", views.PullView.as_view()),
    path("fixes/<uuid:pk>/patch", views.PatchView.as_view()),
]
