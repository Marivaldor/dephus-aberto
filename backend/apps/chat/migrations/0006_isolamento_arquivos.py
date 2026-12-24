from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("chat", "0005_fileuse")]
    operations = [enable_context_rls("chat_fileuse")]
