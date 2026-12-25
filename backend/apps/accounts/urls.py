from django.urls import path

from apps.accounts.views import AvatarView, MeView

urlpatterns = [path("me", MeView.as_view()), path("avatar", AvatarView.as_view())]
