from rest_framework.response import Response

from apps.core.api import ScopedAPIView


class MeView(ScopedAPIView):
    def get(self, request):
        return Response({"email": request.user.email, "first_name": request.user.first_name})
