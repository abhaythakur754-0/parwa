"""Security assertions for migration 054's restricted storage boundary."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine

MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "database" / "alembic" / "versions" / "054_jarvis_restricted_storage.py"
)
spec = importlib.util.spec_from_file_location("migration_054", MIGRATION_PATH)
migration = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(migration)


def test_migration_054_skips_sqlite_without_mutating():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()


def test_migration_054_provisions_non_bypass_login_and_tenant_rls(monkeypatch):
    bind = MagicMock()
    bind.dialect.name = "postgresql"
    bind.engine.url.password = "database-root-password"
    bind.execute.return_value.scalar_one.return_value = "'derived-password'"
    statements = []
    monkeypatch.setattr(migration.op, "get_bind", lambda: bind)
    monkeypatch.setattr(migration.op, "execute", lambda statement: statements.append(str(statement)))

    migration.upgrade()
    sql = "\n".join(statements)

    assert "CREATE ROLE jarvis_storage_app NOLOGIN NOSUPERUSER NOCREATEDB" in sql
    assert "NOCREATEROLE NOREPLICATION NOBYPASSRLS" in sql
    assert "CREATE ROLE jarvis_storage_login LOGIN NOINHERIT NOSUPERUSER NOCREATEDB" in sql
    assert "LOGIN NOINHERIT NOSUPERUSER" in sql
    assert "WITH INHERIT FALSE, SET TRUE" in sql
    assert "ALTER ROLE jarvis_storage_login PASSWORD 'derived-password'" in sql
    # Managed Supabase's postgres role can create a constrained role and set
    # its password, but cannot ALTER ROLE NOSUPERUSER (that requires superuser).
    assert "ALTER ROLE jarvis_storage_app" not in sql
    assert "ALTER ROLE jarvis_storage_login LOGIN" not in sql
    assert "must remain a non-login, non-privileged role" in sql
    assert "has unexpected or excessive role privileges" in sql
    assert "rolsuper" in sql and "rolbypassrls" in sql
    assert "rolinherit" in sql and "rolconnlimit <> 10" in sql
    assert "GRANT USAGE ON SCHEMA public TO jarvis_storage_app" in sql
    assert "REVOKE CREATE ON SCHEMA public FROM jarvis_storage_app, jarvis_storage_login" in sql
    assert "GRANT CONNECT ON DATABASE %I TO jarvis_storage_login" in sql
    assert "current_database()" in sql
    assert "FORCE ROW LEVEL SECURITY" in sql
    assert "current_setting('parwa.tenant_id', true)" in sql
    assert "REVOKE ALL PRIVILEGES ON TABLE public.parwa_escalation_vault FROM PUBLIC, anon, authenticated, service_role" in sql
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.parwa_escalation_vault TO jarvis_storage_app" in sql
    assert "SECURITY DEFINER" not in sql
    assert "BYPASSRLS" not in sql.replace("NOBYPASSRLS", "")


def test_migration_054_limits_legacy_collection_names():
    assert len(migration.LEGACY_STORES) == 20
    assert len(set(migration.LEGACY_STORES)) == 20
    assert "users" not in migration.LEGACY_STORES
    assert "jarvis_notifications" in migration.LEGACY_STORES
