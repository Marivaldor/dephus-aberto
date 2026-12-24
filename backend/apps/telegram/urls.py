from django.urls import path

from apps.telegram import views

urlpatterns = [
    path("telegram", views.TelegramView.as_view()),
    path("telegram/code", views.CodeView.as_view()),
    path("telegram/retry", views.RetryView.as_view()),
    path("telegram/contexts/<slug:slug>", views.ContextView.as_view()),
]
