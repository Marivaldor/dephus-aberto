from allauth.usersessions.models import UserSession
from django.conf import settings
from django.db import transaction
from rest_framework import exceptions
from rest_framework.response import Response

from apps.core.api import RecentSecondFactor, ScopedAPIView
from apps.push import services, tasks
from apps.push.models import Connection, Device


class PushView(ScopedAPIView):
    """Gravar a chave pede segundo fator recente. Desligar, não."""

    def get_permissions(self):
        extra = [RecentSecondFactor()] if self.request.method == "PUT" else []
        return [*super().get_permissions(), *extra]

    def run(self, action, *args):
        try:
            return action(*args)
        except services.Refused as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc

    def answer(self):
        found = Connection.objects.first()
        return Response(
            {
                "state": found.state if found else "",
                "state_label": found.get_state_display() if found else "Não configurado",
                "project": found.project if found else "",
                "error": found.error if found else "",
                "sent_at": found.sent_at if found else None,
                "testing": bool(found and found.test_requested),
                "simulated": settings.AI_SIMULATED,
                "devices": list(Device.objects.values("id", "name", "created_at")),
            }
        )

    def get(self, request):
        return self.answer()

    def put(self, request):
        key, app = (str(request.data.get(name, "")) for name in ("key", "app"))
        self.run(services.configure, request.user, key, app, request._request)
        return self.answer()

    def delete(self, request):
        services.disconnect(request.user, request._request)
        return self.answer()


class TestView(PushView):
    http_method_names = ["post"]

    def post(self, request):
        self.run(services.request_test, request.user)
        owner_id = str(request.user.pk)
        transaction.on_commit(lambda: tasks.run.delay(owner_id))
        return self.answer()


class DeviceView(ScopedAPIView):
    """O próprio aplicativo: pega a identificação do projeto e registra o aparelho."""

    def session(self) -> int:
        key = self.request._request.session.session_key
        return UserSession.objects.values_list("pk", flat=True).get(session_key=key)

    def get(self, request):
        found = Connection.objects.first()
        return Response({"options": found.options if found else None})

    def put(self, request):
        fid, name = (str(request.data.get(field, "")).strip() for field in ("fid", "name"))
        try:
            services.register(request.user, self.session(), fid, name, request._request)
        except services.Refused as exc:
            raise exceptions.ValidationError({"detail": str(exc)}) from exc
        return Response(status=204)

    def delete(self, request):
        Device.objects.filter(owner=request.user, session=self.session()).delete()
        return Response(status=204)
