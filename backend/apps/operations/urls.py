from django.urls import path

from apps.operations import views

urlpatterns = [
    path("operations", views.OperationsView.as_view()),
    path("operations/<slug:kind>/<uuid:pk>", views.OperationView.as_view()),
    path("operations/<slug:kind>/<uuid:pk>/<slug:command>", views.CommandView.as_view()),
]
