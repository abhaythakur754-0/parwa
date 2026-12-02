"""Regression tests for restricted default API privileges."""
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
    / "051_restrict_public_default_privileges.py"
)
_SPEC = importlib.util.spec_from_file_location("migration_051", _MIGRATION_PATH)
_MIGRATION = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(_MIGRATION)


class _Result:
    def __init__(self, rows=(), scalar=None):
        self._rows = list(rows)
        self._scalar = scalar

    def fetchall(self):
        return self._rows

    def scalar_one(self):
        return self._scalar


class _FakePostgresConnection:
    def __init__(self, owner="parwa_ci", roles=("anon", "authenticated")):
        self.dialect = SimpleNamespace(
            name="postgresql",
            identifier_preparer=postgresql.dialect().identifier_preparer,
        )
        self.owner = owner
        self.roles = roles
        self.statements = []

    def exec_driver_sql(self, sql):
        self.statements.append(sql)
        if sql == "SELECT current_user":
            return _Result(scalar=self.owner)
        if sql.startswith("SELECT rolname FROM pg_roles"):
            return _Result(rows=[(role,) for role in self.roles])
        return _Result()


def test_migration_051_skips_sqlite():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            _MIGRATION.upgrade()


def test_migration_051_revokes_api_defaults_for_current_owner(monkeypatch):
    bind = _FakePostgresConnection()
    monkeypatch.setattr(_MIGRATION.op, "get_bind", lambda: bind)

    _MIGRATION.upgrade()
    sql = "\n".join(bind.statements)

    assert "ALTER TABLE public.parwa_escalation_vault" in sql
    assert "ADD COLUMN IF NOT EXISTS original_query TEXT" in sql
    assert "ADD COLUMN IF NOT EXISTS human_guidance TEXT" in sql
    assert "ADD COLUMN IF NOT EXISTS crm_response TEXT" in sql
    assert "ix_parwa_escalation_vault_tenant_status" in sql
    assert (
        "ALTER DEFAULT PRIVILEGES FOR ROLE parwa_ci IN SCHEMA public "
        "REVOKE ALL ON TABLES FROM anon, authenticated"
    ) in sql
    assert (
        "ALTER DEFAULT PRIVILEGES FOR ROLE parwa_ci IN SCHEMA public "
        "REVOKE ALL ON SEQUENCES FROM anon, authenticated"
    ) in sql
    assert (
        "ALTER DEFAULT PRIVILEGES FOR ROLE parwa_ci IN SCHEMA public "
        "REVOKE ALL ON FUNCTIONS FROM anon, authenticated"
    ) in sql
    assert (
        "ALTER DEFAULT PRIVILEGES FOR ROLE parwa_ci "
        "REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC"
    ) in sql
    assert "service_role" not in sql


def test_migration_051_handles_database_without_api_roles(monkeypatch):
    bind = _FakePostgresConnection(owner="ci_owner", roles=())
    monkeypatch.setattr(_MIGRATION.op, "get_bind", lambda: bind)

    _MIGRATION.upgrade()
    sql = "\n".join(bind.statements)

    assert "REVOKE ALL ON TABLES" not in sql
    assert "REVOKE ALL ON SEQUENCES" not in sql
    assert "REVOKE ALL ON FUNCTIONS" not in sql
    assert (
        "ALTER DEFAULT PRIVILEGES FOR ROLE ci_owner "
        "REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC"
    ) in sql
