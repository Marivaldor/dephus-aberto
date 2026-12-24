from django.urls import path

from apps.automations import views

urlpatterns = [
    path("automations", views.AutomationListView.as_view()),
    path("automations/<uuid:pk>", views.AutomationView.as_view()),
    path("automations/<uuid:pk>/switch", views.SwitchView.as_view()),
    path("automations/runs/<uuid:pk>", views.RunView.as_view()),
    path("automations/drafts/<uuid:pk>", views.DraftView.as_view()),
    path("contexts/<slug:slug>/automations", views.ContextAutomationsView.as_view()),
    path("contexts/<slug:slug>/automations/simulate", views.SimulationView.as_view()),
    path("contexts/<slug:slug>/automations/draft", views.ContextDraftsView.as_view()),
]
