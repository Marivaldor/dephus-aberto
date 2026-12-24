from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("notion", "0001_inicial")]
    operations = [
        enable_owner_rls("notion_connection"),
        enable_context_rls("notion_source"),
        enable_context_rls("notion_page"),
        enable_context_rls("notion_submission"),
    ]
