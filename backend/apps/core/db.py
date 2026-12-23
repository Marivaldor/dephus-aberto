"""Isolamento por linha (RLS) e privilégios do papel da aplicação.

A aplicação informa ao PostgreSQL, dentro de cada transação, quem é o usuário e, quando
for o caso, qual é o único contexto visível. Sem essa informação, nenhuma linha aparece.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from django.apps import apps
from django.conf import settings
from django.db import connection, models, transaction
from django.db.migrations.operations import RunSQL

CURRENT_USER_SQL = "NULLIF(current_setting('dephus.user_id', true), '')::uuid"
CURRENT_CONTEXT_SQL = "NULLIF(current_setting('dephus.context_id', true), '')::uuid"


class ContextScopedModel(models.Model):
    """Base de toda tabela com dados de um contexto.

    A migração que cria a tabela deve incluir `enable_context_rls("<tabela>")`.
    O comando `check_isolation` e os testes falham se isso for esquecido.
    """

    rls_required = True

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    context = models.ForeignKey("contexts.Context", on_delete=models.CASCADE, related_name="+")

    class Meta:
        abstract = True


class OwnedModel(models.Model):
    """Preferência do dono, válida para todos os contextos."""

    rls_required = True

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")

    class Meta:
        abstract = True


def activate_scope(user_id, context_id=None) -> None:
    """Define o escopo até o fim da transação atual."""
    if not connection.in_atomic_block:
        raise RuntimeError("O escopo de dados só pode ser definido dentro de uma transação.")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config('dephus.user_id', %s, true),"
            " set_config('dephus.context_id', %s, true)",
            [str(user_id or ""), str(context_id or "")],
        )


@contextmanager
def data_scope(user_id, context_id=None) -> Iterator[None]:
    """Executa um bloco enxergando apenas os dados do usuário e, se dado, de um contexto."""
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT current_setting('dephus.user_id', true),"
                " current_setting('dephus.context_id', true)"
            )
            previous = cursor.fetchone()
        activate_scope(user_id, context_id)
        yield
        activate_scope(*previous)


def _rls_operation(table: str, using: str, check: str) -> RunSQL:
    return RunSQL(
        sql=f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY {table}_scope ON {table} USING ({using}) WITH CHECK ({check});
        """,
        reverse_sql=f"""
            DROP POLICY {table}_scope ON {table};
            ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;
            ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;
        """,
    )


def enable_context_rls(table: str, context_column: str = "context_id") -> RunSQL:
    """Operação de migração: só o dono vê a linha e, com contexto ativo, só o contexto."""
    rule = (
        f"owner_id = {CURRENT_USER_SQL} AND "
        f"({CURRENT_CONTEXT_SQL} IS NULL OR {context_column} = {CURRENT_CONTEXT_SQL})"
    )
    return _rls_operation(table, rule, rule)


def enable_owner_rls(table: str) -> RunSQL:
    """Para preferências do dono que não pertencem a um contexto."""
    rule = f"owner_id = {CURRENT_USER_SQL}"
    return _rls_operation(table, rule, rule)


def on_post_migrate(sender, using, **kwargs) -> None:
    if sender.label == "core":
        apply_grants(using)


def apply_grants(using: str = "default") -> None:
    """Concede ao papel da aplicação somente o necessário. Idempotente."""
    from django.db import connections

    conn = connections[using]
    quote = conn.ops.quote_name
    role = quote(settings.DB_APP_ROLE)
    existing = set(conn.introspection.table_names())
    with conn.cursor() as cursor:
        cursor.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
        cursor.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}"
        )
        cursor.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}")
        for table in [
            "django_migrations",
            *(m._meta.db_table for m in apps.get_models() if getattr(m, "append_only", False)),
        ]:
            if table in existing:
                cursor.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {quote(table)} FROM {role}")


def isolation_problems() -> list[str]:
    """Confere se o banco realmente impõe o isolamento para a conexão atual."""
    problems = []
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_user, rolsuper OR rolbypassrls FROM pg_roles"
            " WHERE rolname = current_user"
        )
        role, bypasses = cursor.fetchone()
        if bypasses:
            problems.append(f"O papel {role} ignora o isolamento por linha.")
        for model in apps.get_models():
            if not getattr(model, "rls_required", False):
                continue
            table = model._meta.db_table
            cursor.execute(
                "SELECT relrowsecurity AND relforcerowsecurity AND EXISTS"
                " (SELECT 1 FROM pg_policy WHERE polrelid = c.oid)"
                " FROM pg_class c WHERE c.oid = to_regclass(%s)",
                [table],
            )
            row = cursor.fetchone()
            if not row or not row[0]:
                problems.append(f"A tabela {table} está sem isolamento por linha.")
    return problems
