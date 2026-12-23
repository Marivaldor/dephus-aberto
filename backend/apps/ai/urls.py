from django.urls import path

from apps.ai.views import AIOverviewView, BudgetsView, ChatGPTView, ProviderView

urlpatterns = [
    path("ai", AIOverviewView.as_view()),
    path("ai/chatgpt", ChatGPTView.as_view()),
    path("ai/budgets", BudgetsView.as_view()),
    path("ai/providers/<slug:slug>", ProviderView.as_view()),
]
