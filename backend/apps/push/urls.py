from django.urls import path

from apps.push import views

urlpatterns = [
    path("push", views.PushView.as_view()),
    path("push/test", views.TestView.as_view()),
    path("push/device", views.DeviceView.as_view()),
]
