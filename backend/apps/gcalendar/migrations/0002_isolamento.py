from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("gcalendar", "0001_inicial")]
    operations = [
        enable_owner_rls("gcalendar_connection"),
        enable_context_rls("gcalendar_submission"),
    ]
