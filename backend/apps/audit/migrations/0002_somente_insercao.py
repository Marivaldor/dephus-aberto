from django.db import migrations

from apps.core.db import CURRENT_CONTEXT_SQL, CURRENT_USER_SQL

SQL = f"""
ALTER TABLE audit_auditevent ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_auditevent FORCE ROW LEVEL SECURITY;

-- Leitura: eventos do usuário e tentativas de login sem conta identificada.
CREATE POLICY audit_auditevent_read ON audit_auditevent FOR SELECT USING (
    {CURRENT_USER_SQL} IS NOT NULL
    AND (user_id = {CURRENT_USER_SQL} OR user_id IS NULL)
    AND ({CURRENT_CONTEXT_SQL} IS NULL OR context_id = {CURRENT_CONTEXT_SQL})
);

-- Inserção: permitida antes do login, mas ninguém registra em nome de outro usuário.
CREATE POLICY audit_auditevent_insert ON audit_auditevent FOR INSERT WITH CHECK (
    {CURRENT_USER_SQL} IS NULL OR user_id IS NULL OR user_id = {CURRENT_USER_SQL}
);

CREATE FUNCTION audit_block_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'A trilha de auditoria não pode ser alterada.';
END $$;

CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_auditevent
    FOR EACH STATEMENT EXECUTE FUNCTION audit_block_change();
"""

REVERSE = """
DROP TRIGGER audit_immutable ON audit_auditevent;
DROP FUNCTION audit_block_change();
DROP POLICY audit_auditevent_insert ON audit_auditevent;
DROP POLICY audit_auditevent_read ON audit_auditevent;
ALTER TABLE audit_auditevent NO FORCE ROW LEVEL SECURITY;
ALTER TABLE audit_auditevent DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
