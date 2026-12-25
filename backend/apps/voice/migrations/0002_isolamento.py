from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("voice", "0001_inicial")]
    operations = [
        enable_owner_rls("voice_preferences"),
        enable_context_rls("voice_recording"),
    ]
