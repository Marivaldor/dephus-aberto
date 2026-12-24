from django.urls import include, path

from apps.core.health import healthz, readyz

urlpatterns = [
    path("healthz", healthz),
    path("readyz", readyz),
    path("_allauth/", include("allauth.headless.urls")),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.contexts.urls")),
    path("api/v1/", include("apps.audit.urls")),
    path("api/v1/", include("apps.ai.urls")),
    path("api/v1/", include("apps.notifications.urls")),
    path("api/v1/", include("apps.policy.urls")),
    path("api/v1/", include("apps.memory.urls")),
    path("api/v1/", include("apps.todo.urls")),
    path("api/v1/", include("apps.agenda.urls")),
    path("api/v1/", include("apps.knowledge.urls")),
    path("api/v1/", include("apps.github.urls")),
    path("api/v1/", include("apps.gcalendar.urls")),
    path("api/v1/", include("apps.notion.urls")),
    path("api/v1/", include("apps.mcp.urls")),
    path("api/v1/", include("apps.planning.urls")),
    path("api/v1/", include("apps.research.urls")),
    path("api/v1/", include("apps.meetings.urls")),
    path("api/v1/", include("apps.skills.urls")),
    path("api/v1/", include("apps.chat.urls")),
    path("api/v1/", include("apps.erp.urls")),
    path("api/v1/", include("apps.heartbeat.urls")),
    path("api/v1/", include("apps.briefing.urls")),
    path("api/v1/", include("apps.telegram.urls")),
    path("api/v1/", include("apps.automations.urls")),
    path("api/v1/", include("apps.operations.urls")),
]
