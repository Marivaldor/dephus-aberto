from django.urls import path

from apps.briefing.views import BriefingSettingsView, BriefingView

urlpatterns = [
    path("briefing", BriefingView.as_view()),
    path("briefing/settings", BriefingSettingsView.as_view()),
]
