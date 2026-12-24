from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("coding", "0001_inicial")]
    operations = [enable_context_rls("coding_fix"), enable_context_rls("coding_workspace")]
