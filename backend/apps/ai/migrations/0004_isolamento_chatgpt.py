from django.db import migrations

from apps.core.db import enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("ai", "0003_plano_chatgpt")]
    operations = [enable_owner_rls("ai_chatgptconnection")]
