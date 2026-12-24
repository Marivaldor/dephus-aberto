from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("briefing", "0001_initial")]
    operations = [
        enable_owner_rls("briefing_briefingsettings"),
        enable_owner_rls("briefing_briefing"),
        enable_context_rls("briefing_briefingitem"),
    ]
