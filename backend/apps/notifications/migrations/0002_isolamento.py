from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("notifications", "0001_initial")]
    operations = [
        enable_context_rls("notifications_notification"),
        enable_owner_rls("notifications_notificationsettings"),
    ]
