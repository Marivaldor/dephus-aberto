from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("planning", "0001_initial")]
    operations = [
        enable_context_rls("planning_plan"),
        enable_context_rls("planning_planversion"),
    ]
