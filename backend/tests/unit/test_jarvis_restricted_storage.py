"""Focused security tests for restricted Jarvis PostgreSQL storage."""
import importlib.util
from pathlib import Path
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[2]

def _load_module(module_name, relative_path):
    spec = importlib.util.spec_from_file_location(module_name, BACKEND / relative_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module

jarvis_storage = _load_module(
    "parwa_jarvis_storage_test", "app/core/jarvis_pipeline/jarvis_storage.py"
)
sys.modules["app.core.jarvis_pipeline.jarvis_storage"] = jarvis_storage
jarvis_db = _load_module(
    "parwa_jarvis_db_test", "app/core/jarvis_pipeline/jarvis_db.py"
)


def test_legacy_table_allowlist_is_exact_and_does_not_accept_input():
    assert len(jarvis_db.LEGACY_STORAGE_TABLES) == 20
    assert "jarvis_notifications" in jarvis_db.LEGACY_STORAGE_TABLES
    assert "users" not in jarvis_db.LEGACY_STORAGE_TABLES
    assert "jarvis_notifications;DROP TABLE users" not in jarvis_db.LEGACY_STORAGE_TABLES


def test_tenant_query_rejects_conflicting_active_context(monkeypatch):
    import app.core.tenant_context as tenant_context_module
    monkeypatch.setattr(tenant_context_module, "get_tenant_context", lambda: "tenant-a")
    with pytest.raises(PermissionError, match="does not match"):
        jarvis_db._tenant_from_query("tenant_id=eq.tenant-b")


def test_tenant_payload_rejects_conflicting_tenant_and_company_ids():
    with pytest.raises(ValueError, match="Conflicting tenant identifiers"):
        jarvis_db._tenant_from_query(
            payload={"tenant_id": "tenant-a", "company_id": "tenant-b"}
        )


def test_tenant_query_requires_nonempty_tenant(monkeypatch):
    import app.core.tenant_context as tenant_context_module
    monkeypatch.setattr(tenant_context_module, "get_tenant_context", lambda: None)
    with pytest.raises(RuntimeError, match="Verified tenant"):
        jarvis_db._tenant_from_query("")


def test_tenant_query_rejects_duplicate_conflicting_filters():
    with pytest.raises(ValueError, match="Conflicting tenant"):
        jarvis_db._tenant_from_query(
            "tenant_id=eq.tenant-a&company_id=eq.tenant-b"
        )


def test_tenant_id_validation_rejects_control_chars_and_overflow():
    with pytest.raises(ValueError):
        jarvis_storage.validate_tenant_id("tenant\nmalicious")
    with pytest.raises(ValueError):
        jarvis_storage.validate_tenant_id("x" * 256)
    with pytest.raises(ValueError):
        jarvis_storage.validate_tenant_id("tenant-a&tenant_id=eq.tenant-b")
    with pytest.raises(RuntimeError):
        jarvis_storage.validate_tenant_id(None)


def test_database_url_requires_tls_and_postgres():
    secure = jarvis_storage._secure_url(
        "postgresql+psycopg://user:pass@db.example.test:5432/postgres"
    )
    assert "sslmode=require" in secure
    strict = jarvis_storage._secure_url(
        "postgresql://user:pass@db.example.test:5432/postgres?sslmode=verify-full"
    )
    assert "sslmode=verify-full" in strict
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        jarvis_storage._secure_url("sqlite:///./local.db")



def test_restricted_url_derives_session_pooler_from_existing_database_url():
    derived = jarvis_storage._derive_restricted_url(
        "postgresql://postgres.fmpibdauppnzfisodkhp:p%40ss@aws-1-ap-northeast-1.pooler.supabase.com:6543/postgres?sslmode=require",
        "separate p@ssword/with symbols",
    )
    from urllib.parse import urlsplit, unquote
    parsed = urlsplit(derived)
    assert parsed.hostname == "aws-1-ap-northeast-1.pooler.supabase.com"
    assert parsed.port == 5432
    assert unquote(parsed.username or "") == "jarvis_storage_login.fmpibdauppnzfisodkhp"
    assert unquote(parsed.password or "") == "separate p@ssword/with symbols"
    assert "sslmode=require" in parsed.query


def test_restricted_password_is_domain_separated_and_supports_explicit_override():
    import hashlib
    import hmac

    base = "postgresql://postgres:database-secret@localhost:5432/postgres"
    expected = hmac.new(
        b"database-secret", b"PARWA/JARVIS-DATABASE-LOGIN/V1", hashlib.sha256
    ).hexdigest()
    assert jarvis_storage._derive_restricted_password(base) == expected
    assert jarvis_storage._derive_restricted_password(base, "explicit-secret") == "explicit-secret"


def test_restricted_url_uses_domain_separated_hmac_when_no_override_is_supplied():
    import hashlib
    import hmac
    from urllib.parse import urlsplit, unquote

    master = "the-existing-database-secret"
    derived = jarvis_storage._derive_restricted_url(
        "postgresql://postgres.fmpibdauppnzfisodkhp:the-existing-database-secret@"
        "aws-1-ap-northeast-1.pooler.supabase.com:6543/postgres"
    )
    parsed = urlsplit(derived)
    expected = hmac.new(
        master.encode(), b"PARWA/JARVIS-DATABASE-LOGIN/V1", hashlib.sha256
    ).hexdigest()
    assert unquote(parsed.password or "") == expected


def test_restricted_url_derives_local_database_login_without_pooler_suffix():
    derived = jarvis_storage._derive_restricted_url(
        "postgresql://parwa:app-password@db:5432/parwa_db",
        "restricted-password",
    )
    from urllib.parse import urlsplit
    parsed = urlsplit(derived)
    assert parsed.hostname == "db"
    assert parsed.port == 5432
    assert parsed.username == "jarvis_storage_login"
    assert parsed.password == "restricted-password"
    assert "sslmode=disable" not in parsed.query


def test_restricted_url_rejects_pooler_username_without_project_ref():
    with pytest.raises(RuntimeError, match="PROJECT_REF"):
        jarvis_storage._derive_restricted_url(
            "postgresql://postgres:password@aws-1-ap-northeast-1.pooler.supabase.com:6543/postgres",
            "restricted-password",
        )

def test_production_storage_fails_closed_without_database_url(monkeypatch):
    monkeypatch.setattr(jarvis_db, "JARVIS_DATABASE_URL", "")
    monkeypatch.setattr(jarvis_db, "IS_PRODUCTION", True)
    jarvis_db.reset_db()
    with pytest.raises(RuntimeError, match="JARVIS_DATABASE_URL"):
        jarvis_db.get_db()
    assert jarvis_db._backend is None


def test_nonproduction_storage_retains_memory_mode(monkeypatch):
    monkeypatch.setattr(jarvis_db, "JARVIS_DATABASE_URL", "")
    monkeypatch.setattr(jarvis_db, "IS_PRODUCTION", False)
    jarvis_db.reset_db()
    assert isinstance(jarvis_db.get_db(), jarvis_db.InMemoryBackend)
    jarvis_db.reset_db()


def test_patch_filter_sql_uses_bound_values_and_rejects_injection():
    params = {}
    sql = jarvis_db._postgrest_condition("notification_key", "eq.PARWA-NFY-001", params, 1)
    assert "payload ->> :field_1 = :v_1" == sql
    assert params == {"field_1": "notification_key", "v_1": "PARWA-NFY-001"}
    with pytest.raises(ValueError):
        jarvis_db._postgrest_condition("id; DROP TABLE", "eq.x", {}, 0)
    with pytest.raises(ValueError):
        jarvis_db._postgrest_condition("id", "or.(x.eq.y)", {}, 0)


def test_storage_url_rejects_unencrypted_remote_override():
    # sslmode=disable must be upgraded to TLS for all external database hosts.
    secure = jarvis_storage._secure_url(
        "postgresql://user:pass@pooler.example.test:5432/postgres?sslmode=disable"
    )
    assert "sslmode=require" in secure
    assert "sslmode=disable" not in secure


def test_restricted_role_connection_scopes_tenant_per_transaction(monkeypatch):
    from contextlib import contextmanager

    calls = []

    class FakeConnection:
        def begin(self):
            calls.append("begin")
            return FakeTransaction()

        def exec_driver_sql(self, sql):
            calls.append(sql)

        def execute(self, statement, params):
            calls.append((str(statement), params))

    class FakeTransaction:
        def commit(self):
            calls.append("commit")

        def rollback(self):
            calls.append("rollback")

    class FakeEngine:
        @contextmanager
        def connect(self):
            yield FakeConnection()

    monkeypatch.setattr(jarvis_storage, "get_engine", lambda: FakeEngine())
    with jarvis_storage.tenant_connection("tenant-a"):
        pass
    assert "SET LOCAL ROLE jarvis_storage_app" in calls
    assert (
        "SELECT set_config('parwa.tenant_id', :tenant_id, true)",
        {"tenant_id": "tenant-a"},
    ) in calls
    assert calls[-1] == "commit"


def test_storage_url_allows_plaintext_only_for_private_docker_db_host():
    local = jarvis_storage._secure_url(
        "postgresql://user:pass@db:5432/parwa_db?sslmode=disable"
    )
    assert "sslmode=disable" in local
    remote = jarvis_storage._secure_url(
        "postgresql://user:pass@db.example.test:5432/postgres?sslmode=disable"
    )
    assert "sslmode=require" in remote


@pytest.mark.asyncio
async def test_memory_notifications_sort_critical_first_and_apply_minimum_priority():
    backend = jarvis_db.InMemoryBackend()
    backend._notifications = {
        "low": {"tenant_id": "tenant-a", "priority": "LOW", "is_resolved": False, "created_at": 10},
        "critical": {"tenant_id": "tenant-a", "priority": "CRITICAL", "is_resolved": False, "created_at": 10},
        "high": {"tenant_id": "tenant-a", "priority": "HIGH", "is_resolved": False, "created_at": 10},
        "medium": {"tenant_id": "tenant-a", "priority": "MEDIUM", "is_resolved": False, "created_at": 10},
    }
    all_rows = await backend.get_notifications("tenant-a")
    assert [row["priority"] for row in all_rows] == ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    high_or_above = await backend.get_notifications("tenant-a", min_priority="HIGH")
    assert [row["priority"] for row in high_or_above] == ["CRITICAL", "HIGH"]


@pytest.mark.asyncio
async def test_postgres_notifications_sort_and_filter_priorities(monkeypatch):
    backend = object.__new__(jarvis_db.PostgresBackend)
    async def fake_get(_table, _query):
        return [
            {"priority": "LOW", "created_at": "2026-12-03T10:00:00+00:00"},
            {"priority": "MEDIUM", "created_at": "2026-12-03T11:00:00+00:00"},
            {"priority": "CRITICAL", "created_at": "2026-12-03T09:00:00+00:00"},
            {"priority": "HIGH", "created_at": "2026-12-03T12:00:00+00:00"},
        ]
    monkeypatch.setattr(backend, "_rest_get", fake_get)
    high_or_above = await backend.get_notifications("tenant-a", min_priority="HIGH")
    assert [row["priority"] for row in high_or_above] == ["CRITICAL", "HIGH"]
    assert all(row["backend"] == "postgres" for row in high_or_above)


def test_password_sync_uses_db_quoted_literal_and_disposes_admin_engine(monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    import app.config

    calls = []

    class Result:
        def scalar_one(self):
            return "'quoted-hmac-password'"

    class FakeConnection:
        def execute(self, statement, params):
            calls.append((str(statement), params))
            return Result()

        def exec_driver_sql(self, statement):
            calls.append(statement)

    class FakeEngine:
        @contextmanager
        def begin(self):
            yield FakeConnection()

        def dispose(self):
            calls.append("disposed")

    monkeypatch.setattr(
        app.config,
        "get_settings",
        lambda: SimpleNamespace(
            JARVIS_DATABASE_URL="",
            JARVIS_DATABASE_PASSWORD="",
            DATABASE_URL="postgresql://postgres:database-secret@localhost:5432/postgres",
        ),
    )
    monkeypatch.setattr(jarvis_storage, "create_engine", lambda *args, **kwargs: FakeEngine())

    jarvis_storage.sync_restricted_login_password()

    assert calls[0][0] == "SELECT quote_literal(:password)"
    assert calls[0][1]["password"] == jarvis_storage._derive_restricted_password(
        "postgresql://postgres:database-secret@localhost:5432/postgres"
    )
    assert calls[1] == "ALTER ROLE jarvis_storage_login PASSWORD 'quoted-hmac-password'"
    assert calls[2] == "disposed"


def test_jarvis_adapter_uses_shared_derived_restricted_database_url(monkeypatch):
    # Other legacy tests load the module under alternate import names; restore
    # the canonical reference used by jarvis_db before patching its resolver.
    monkeypatch.setitem(
        sys.modules, "app.core.jarvis_pipeline.jarvis_storage", jarvis_storage
    )
    monkeypatch.setattr(
        jarvis_storage,
        "_get_config",
        lambda: (
            "postgresql+psycopg://jarvis_storage_login.project:secret@"
            "aws-1-ap-northeast-1.pooler.supabase.com:5432/postgres?sslmode=require",
            True,
        ),
    )
    assert jarvis_db._get_storage_config() == (
        "postgresql+psycopg://jarvis_storage_login.project:secret@"
        "aws-1-ap-northeast-1.pooler.supabase.com:5432/postgres?sslmode=require",
        True,
    )
