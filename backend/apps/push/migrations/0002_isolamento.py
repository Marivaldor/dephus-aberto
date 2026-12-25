from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("push", "0001_inicial")]
    operations = [
        enable_owner_rls("push_connection"),
        enable_owner_rls("push_device"),
        enable_context_rls("push_sent"),
    ]
