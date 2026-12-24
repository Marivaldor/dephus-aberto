from django.urls import path

from apps.meetings import views

urlpatterns = [
    path("contexts/<slug:slug>/meetings", views.MeetingListView.as_view()),
    path("meetings/<uuid:pk>", views.MeetingView.as_view()),
    path("meetings/<uuid:pk>/preparation", views.PreparationView.as_view()),
    path("meetings/<uuid:pk>/transcript", views.TranscriptView.as_view()),
    path("meetings/<uuid:pk>/read", views.ReadView.as_view()),
    path("meetings/<uuid:pk>/cancel", views.CancelView.as_view()),
    path("meetings/<uuid:pk>/items", views.ItemListView.as_view()),
    path("meetings/<uuid:pk>/items/<uuid:item>", views.ItemView.as_view()),
    path("meetings/<uuid:pk>/approve", views.ApproveView.as_view()),
    path("meetings/<uuid:pk>/reopen", views.ReopenView.as_view()),
    path("meetings/<uuid:pk>/tasks", views.TasksView.as_view()),
    path("meetings/<uuid:pk>/decisions", views.DecisionsView.as_view()),
    path("meetings/<uuid:pk>/file", views.FileView.as_view()),
    path("meetings/<uuid:pk>/notion", views.NotionView.as_view()),
    path("meetings/<uuid:pk>/markdown", views.MarkdownView.as_view()),
]
