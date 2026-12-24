from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("research", "0001_initial")]
    operations = [
        enable_context_rls("research_research"),
        enable_context_rls("research_source"),
        enable_context_rls("research_event"),
    ]
