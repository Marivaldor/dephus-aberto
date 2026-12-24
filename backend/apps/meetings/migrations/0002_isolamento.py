from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("meetings", "0001_inicial")]
    operations = [
        enable_context_rls("meetings_meeting"),
        enable_context_rls("meetings_transcript"),
        enable_context_rls("meetings_item"),
    ]
