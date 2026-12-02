"""Regression checks for Jarvis RLS lockdown and the vault retry RPC migration."""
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
    / "050_jarvis_rls_and_vault_retry.py"
)
_SPEC = importlib.util.spec_from_file_location("migration_050", _MIGRATION_PATH)
_MIGRATION = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(_MIGRATION)


def test_migration_050_skips_sqlite():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            _MIGRATION.upgrade()


def test_migration_050_revokes_public_jarvis_access_and_creates_typed_rpc(monkeypatch):
    bind = MagicMock()
    bind.dialect.name = "postgresql"
    execute = MagicMock()
    monkeypatch.setattr(_MIGRATION.op, "get_bind", lambda: bind)
    monkeypatch.setattr(_MIGRATION.op, "execute", execute)

    _MIGRATION.upgrade()

    sql = "\n".join(str(item.args[0]) for item in execute.call_args_list)
    assert "CREATE TABLE IF NOT EXISTS public.jarvis_message_queue" in sql
    assert "CREATE TABLE IF NOT EXISTS public.parwa_escalation_vault" in sql
    assert "escalation_id VARCHAR(36) PRIMARY KEY" in sql
    assert "payload JSONB" in sql
    assert "'anon' = ANY(roles)" in sql
    assert "left(tablename, 7) = 'jarvis_'" in sql
    assert "DROP POLICY IF EXISTS" in sql
    assert "ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY" in sql
    assert "REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon, authenticated" in sql
    assert "GRANT ALL PRIVILEGES ON TABLE public.%I TO service_role" in sql
    assert "CREATE OR REPLACE FUNCTION public.increment_reprocess_attempts(p_escalation_id text)" in sql
    assert "COALESCE(reprocess_attempts, 0) + 1" in sql
    assert "SECURITY INVOKER" in sql
    assert "GRANT EXECUTE ON FUNCTION public.increment_reprocess_attempts(text) TO service_role" in sql
    assert "FROM PUBLIC, anon, authenticated" in sql
