from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("automations", "0001_initial")]
    operations = [
        enable_context_rls("automations_automation"),
        enable_context_rls("automations_run"),
    ]
