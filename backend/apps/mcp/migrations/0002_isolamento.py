from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("mcp", "0001_inicial")]
    operations = [
        enable_context_rls("mcp_server"),
        enable_context_rls("mcp_servertool"),
        enable_context_rls("mcp_call"),
    ]
