from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("agenda", "0003_calendarios")]
    operations = [enable_context_rls("agenda_calendar")]
