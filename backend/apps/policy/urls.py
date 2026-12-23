from django.urls import path

from apps.policy.views import ActionListView, AuthorizationView, DecisionView, StopView

urlpatterns = [
    path("actions", ActionListView.as_view()),
    path("actions/<uuid:pk>/approve", DecisionView.as_view(approve=True)),
    path("actions/<uuid:pk>/reject", DecisionView.as_view()),
    path("authorizations", AuthorizationView.as_view()),
    path("stop", StopView.as_view()),
]
