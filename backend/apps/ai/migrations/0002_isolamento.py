from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("ai", "0001_initial")]
    operations = [
        enable_owner_rls("ai_providercredential"),
        enable_owner_rls("ai_aisettings"),
        enable_owner_rls("ai_budget"),
        enable_context_rls("ai_usagerecord"),
    ]
