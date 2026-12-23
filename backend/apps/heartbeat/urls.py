from django.urls import path

from apps.heartbeat.views import CollectorView, HeartbeatView, StatusView

urlpatterns = [
    path("status", StatusView.as_view()),
    path("heartbeat", HeartbeatView.as_view()),
    path("heartbeat/collectors/<slug:key>", CollectorView.as_view()),
]
