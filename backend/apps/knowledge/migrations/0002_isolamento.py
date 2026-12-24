from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("knowledge", "0001_initial")]
    operations = [
        enable_context_rls("knowledge_document"),
        enable_context_rls("knowledge_documentfile"),
        enable_context_rls("knowledge_chunk"),
    ]
