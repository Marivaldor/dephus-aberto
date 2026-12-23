from django.urls import path

from apps.notifications.views import (
    NotificationDetailView,
    NotificationListView,
    NotificationReadView,
    NotificationSettingsView,
)

urlpatterns = [
    path("notifications", NotificationListView.as_view()),
    path("notifications/read", NotificationReadView.as_view()),
    path("notifications/settings", NotificationSettingsView.as_view()),
    path("notifications/<uuid:pk>", NotificationDetailView.as_view()),
]
