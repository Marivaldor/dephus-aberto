from django.db import migrations

from apps.core.db import enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_avatar")]
    operations = [enable_owner_rls("accounts_avatar")]
