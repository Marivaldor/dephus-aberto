from django.db import migrations

from apps.core.db import enable_context_rls


class Migration(migrations.Migration):
    dependencies = [("contexts", "0001_initial")]

    # Na própria tabela de contextos, o identificador do contexto é a chave primária.
    operations = [enable_context_rls("contexts_context", context_column="id")]
