from django.urls import path

from apps.gcalendar import views

urlpatterns = [
    path("google-calendar", views.GoogleView.as_view()),
    path("google-calendar/retry", views.RetryView.as_view()),
    path("google-calendar/refresh", views.RefreshView.as_view()),
    path("google-calendar/calendars", views.CalendarListView.as_view()),
    path("google-calendar/calendars/<uuid:pk>", views.CalendarView.as_view()),
]
