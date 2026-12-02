"""Regression tests for public execution revocation on app-owned functions."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "database"
    / "alembic"
    / "versions"
    / "053_revoke_public_app_function_execution.py"
)
_SPEC = importlib.util.spec_from_file_location("migration_053", _MIGRATION_PATH)
_MIGRATION = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(_MIGRATION)


class _Result:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def fetchall(self):
        return self._rows


class _FakePostgresConnection:
    def __init__(self, signatures, roles=("anon", "authenticated")):
        self.dialect = SimpleNamespace(
            name="postgresql",
            identifier_preparer=postgresql.dialect().identifier_preparer,
        )
        self.signatures = list(signatures)
        self.roles = list(roles)
        self.statements = []

    def exec_driver_sql(self, sql):
        self.statements.append(sql)
        if "FROM pg_proc" in sql and "pg_get_function_identity_arguments" in sql:
            return _Result((signature,) for signature in self.signatures)
        if sql.startswith("SELECT rolname FROM pg_roles"):
            return _Result((role,) for role in self.roles)
        return _Result()


def test_migration_053_skips_sqlite():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            _MIGRATION.upgrade()


def test_migration_053_revokes_app_functions_but_keeps_service_role(monkeypatch):
    bind = _FakePostgresConnection(
        [
            "public.cascade_delete_agent(character varying)",
            "public.cleanup_old_ticket_messages(integer)",
            "public.increment_reprocess_attempts(text)",
        ]
    )
    monkeypatch.setattr(_MIGRATION.op, "get_bind", lambda: bind)

    _MIGRATION.upgrade()
    function_query = next(
        statement for statement in bind.statements if "FROM pg_proc" in statement
    )
    assert "quote_ident(n.nspname)" in function_query
    assert "%" not in function_query  # psycopg treats percent tokens as placeholders

    revokes = [statement for statement in bind.statements if statement.startswith("REVOKE")]
    assert len(revokes) == 3
    assert all("FROM PUBLIC, anon, authenticated" in statement for statement in revokes)
    assert any("cascade_delete_agent" in statement for statement in revokes)
    assert any("cleanup_old_ticket_messages" in statement for statement in revokes)
    assert any("increment_reprocess_attempts" in statement for statement in revokes)
    assert all("service_role" not in statement for statement in revokes)


def test_migration_053_handles_database_without_api_roles(monkeypatch):
    bind = _FakePostgresConnection(
        ["public.cascade_delete_agent(character varying)"],
        roles=(),
    )
    monkeypatch.setattr(_MIGRATION.op, "get_bind", lambda: bind)

    _MIGRATION.upgrade()
    revokes = [statement for statement in bind.statements if statement.startswith("REVOKE")]

    assert revokes == [
        "REVOKE EXECUTE ON FUNCTION public.cascade_delete_agent(character varying) FROM PUBLIC"
    ]
