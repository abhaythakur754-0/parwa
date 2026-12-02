"""Regression tests for restricted default API privileges."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine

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


def test_migration_051_skips_sqlite():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            _MIGRATION.upgrade()


def test_migration_051_revokes_anon_and_authenticated_defaults_only(monkeypatch):
    bind = MagicMock()
    bind.dialect.name = "postgresql"
    executed = []
    monkeypatch.setattr(_MIGRATION.op, "get_bind", lambda: bind)
    monkeypatch.setattr(
        _MIGRATION.op,
        "execute",
        lambda statement: executed.append(str(statement)),
    )

    _MIGRATION.upgrade()
    sql = "\n".join(executed)

    assert "ALTER TABLE public.parwa_escalation_vault" in sql
    assert "ADD COLUMN IF NOT EXISTS original_query TEXT" in sql
    assert "ADD COLUMN IF NOT EXISTS human_guidance TEXT" in sql
    assert "ADD COLUMN IF NOT EXISTS crm_response TEXT" in sql
    assert "ix_parwa_escalation_vault_tenant_status" in sql
    assert "ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public" in sql
    assert "REVOKE ALL ON TABLES FROM anon, authenticated" in sql
    assert "REVOKE ALL ON SEQUENCES FROM anon, authenticated" in sql
    assert "REVOKE ALL ON FUNCTIONS FROM anon, authenticated" in sql
    assert (
        "ALTER DEFAULT PRIVILEGES FOR ROLE postgres\n"
        "        REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC"
    ) in sql
    assert "FROM anon, authenticated, service_role" not in sql
    assert "REVOKE ALL ON TABLES FROM service_role" not in sql
