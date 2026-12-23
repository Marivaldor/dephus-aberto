from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import DatabaseError, connection, transaction

from apps.audit.models import AuditEvent
from apps.audit.services import record
from apps.contexts.models import Context
from apps.core.db import ContextScopedModel, activate_scope, data_scope, isolation_problems


def raw(sql, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return cursor.fetchall()


def test_tests_run_with_the_restricted_role(db_as_app):
    assert raw("SELECT current_user") == [("dephus_app",)]
    assert isolation_problems() == []


def test_without_scope_nothing_is_visible(owner):
    assert Context.objects.count() == 0
    assert raw("SELECT count(*) FROM contexts_context") == [(0,)]


def test_user_only_sees_own_rows_even_with_raw_sql(owner, other_user):
    with data_scope(owner.pk):
        assert Context.objects.count() == 5
        rows = raw("SELECT DISTINCT owner_id FROM contexts_context")
        assert rows == [(owner.pk,)]
        assert raw("SELECT * FROM contexts_context WHERE owner_id = %s", [other_user.pk]) == []


def test_active_context_hides_the_others(owner):
    with data_scope(owner.pk):
        work = Context.objects.get(slug="profissional")
        empresa = Context.objects.get(slug="empresa")
        record("teste", user_id=owner.pk, context_id=work.pk)
        record("teste", user_id=owner.pk, context_id=empresa.pk)
    with data_scope(owner.pk, empresa.pk):
        assert raw("SELECT slug FROM contexts_context") == [("empresa",)]
        assert raw("SELECT context_id FROM audit_auditevent") == [(empresa.pk,)]


def test_scope_is_restored_after_nested_block(owner):
    with data_scope(owner.pk):
        pk = Context.objects.first().pk
        with data_scope(owner.pk, pk):
            assert Context.objects.count() == 1
        assert Context.objects.count() == 5
    assert Context.objects.count() == 0


def test_cannot_write_into_another_users_data(owner, other_user):
    with data_scope(owner.pk):
        with pytest.raises(DatabaseError), transaction.atomic():
            Context.objects.create(owner=other_user, slug="invasor", name="Invasor")


@pytest.mark.parametrize(
    "sql", ["UPDATE audit_auditevent SET action = 'x'", "DELETE FROM audit_auditevent"]
)
def test_audit_cannot_be_changed_by_the_application(owner, sql):
    record("teste", user_id=owner.pk)
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql)


def test_audit_cannot_be_changed_even_by_the_table_owner(db):
    AuditEvent.objects.create(action="teste")
    with pytest.raises(DatabaseError, match="não pode ser alterada"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("DELETE FROM audit_auditevent")


def test_every_context_scoped_model_declares_isolation():
    for model in apps.get_models():
        if issubclass(model, ContextScopedModel):
            assert model.rls_required


def test_scope_requires_a_transaction(monkeypatch):
    monkeypatch.setattr("apps.core.db.connection", SimpleNamespace(in_atomic_block=False))
    with pytest.raises(RuntimeError):
        activate_scope("qualquer")
