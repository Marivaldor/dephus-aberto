from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("telegram", "0001_inicial")]
    operations = [
        enable_owner_rls("telegram_connection"),
        enable_context_rls("telegram_permission"),
        enable_context_rls("telegram_delivery"),
    ]
