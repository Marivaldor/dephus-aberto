from django.urls import path

from apps.chat.views import (
    ChooseView,
    ConversationListView,
    ConversationView,
    EventsView,
    MessagesView,
    StopView,
)

urlpatterns = [
    path("contexts/<slug:slug>/conversations", ConversationListView.as_view()),
    path("conversations/<uuid:pk>", ConversationView.as_view()),
    path("conversations/<uuid:pk>/messages", MessagesView.as_view()),
    path("messages/<uuid:pk>/events", EventsView.as_view()),
    path("tool-calls/<uuid:pk>/choose", ChooseView.as_view()),
    path("messages/<uuid:pk>/stop", StopView.as_view()),
]
