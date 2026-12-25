from django.urls import path

from apps.voice import views

urlpatterns = [
    path("voice", views.PreferencesView.as_view()),
    path("voice/recordings", views.RecordingListView.as_view()),
    path("voice/recordings/<uuid:pk>", views.RecordingView.as_view()),
    path("contexts/<slug:slug>/dictation", views.DictationView.as_view()),
]
