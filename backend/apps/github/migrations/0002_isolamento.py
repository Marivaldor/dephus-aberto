from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("github", "0001_inicial")]
    operations = [
        enable_owner_rls("github_connection"),
        enable_context_rls("github_repository"),
        enable_context_rls("github_item"),
        enable_context_rls("github_check"),
        enable_context_rls("github_submission"),
    ]
