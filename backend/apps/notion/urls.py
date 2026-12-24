from django.urls import path

from apps.notion import views

urlpatterns = [
    path("notion", views.NotionView.as_view()),
    path("notion/retry", views.RetryView.as_view()),
    path("notion/refresh", views.RefreshView.as_view()),
    path("notion/sources", views.SourceListView.as_view()),
    path("notion/sources/<uuid:pk>", views.SourceView.as_view()),
]
