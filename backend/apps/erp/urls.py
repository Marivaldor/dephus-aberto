from django.urls import path

from apps.erp.views import ERPView

urlpatterns = [path("empresa/<slug:resource>", ERPView.as_view())]
