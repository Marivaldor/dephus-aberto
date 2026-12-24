from django.urls import path

from apps.mcp import views

urlpatterns = [
    path("mcp", views.McpView.as_view()),
    path("mcp/servers/<uuid:pk>", views.ServerView.as_view()),
    path("mcp/servers/<uuid:pk>/retry", views.RetryView.as_view()),
    path("mcp/servers/<uuid:pk>/refresh", views.RefreshView.as_view()),
    path("mcp/tools/<uuid:pk>", views.ToolView.as_view()),
]
