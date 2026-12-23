from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("heartbeat", "0001_initial")]
    operations = [
        enable_context_rls("heartbeat_signal"),
        enable_context_rls("heartbeat_decision"),
        enable_owner_rls("heartbeat_collectorrule"),
        enable_owner_rls("heartbeat_heartbeatrun"),
    ]
