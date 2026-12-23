from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("chat", "0003_memoryuse")]
    operations = [enable_context_rls("chat_memoryuse")]
