from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("skills", "0001_initial")]
    operations = [
        enable_context_rls("skills_skill"),
        enable_context_rls("skills_skillversion"),
    ]
