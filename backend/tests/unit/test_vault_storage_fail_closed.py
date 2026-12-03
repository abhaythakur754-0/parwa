"""Production escalation-vault storage must use the restricted PostgreSQL role."""
import importlib.util
from datetime import datetime, timezone
from pathlib import Path

import pytest
import sys

MODULE = (
    Path(__file__).resolve().parents[2]
    / "app" / "core" / "escalation_vault" / "vault_db.py"
)
spec = importlib.util.spec_from_file_location("parwa_vault_db_test", MODULE)
vault_db = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(vault_db)

STORAGE_MODULE = (
    Path(__file__).resolve().parents[2]
    / "app" / "core" / "jarvis_pipeline" / "jarvis_storage.py"
)
storage_spec = importlib.util.spec_from_file_location("parwa_jarvis_storage_test", STORAGE_MODULE)
storage_module = importlib.util.module_from_spec(storage_spec)
assert storage_spec.loader is not None
storage_spec.loader.exec_module(storage_module)
sys.modules["app.core.jarvis_pipeline.jarvis_storage"] = storage_module


def reset(monkeypatch):
    vault_db.reset_vault_db()
    monkeypatch.setattr(vault_db, "JARVIS_DATABASE_URL", "")
    monkeypatch.setattr(vault_db, "IS_PRODUCTION", True)


def test_production_vault_fails_closed_without_restricted_database_url(monkeypatch):
    reset(monkeypatch)
    with pytest.raises(RuntimeError, match="refusing in-memory fallback"):
        vault_db.get_vault_db()
    assert vault_db._vault_db_instance is None


def test_production_vault_uses_restricted_postgres_backend(monkeypatch):
    reset(monkeypatch)
    monkeypatch.setattr(
        vault_db, "JARVIS_DATABASE_URL",
        "postgresql+psycopg://jarvis_storage_login.project:secret@example.test:5432/postgres?sslmode=require",
    )
    client = vault_db.get_vault_db()
    assert isinstance(client, vault_db.PostgresVaultDB)
    assert not hasattr(client, "_headers")


def test_nonproduction_can_use_in_memory(monkeypatch):
    reset(monkeypatch)
    monkeypatch.setattr(vault_db, "IS_PRODUCTION", False)
    assert isinstance(vault_db.get_vault_db(), vault_db.InMemoryVaultDB)


def test_postgres_vault_serializes_json_text_and_timestamps():
    now = datetime.now(timezone.utc).isoformat()
    encoded = vault_db.PostgresVaultDB._serialize({
        "action_details": {"refund": {"amount": 25}},
        "knowledge_context": [{"article": "policy"}],
        "created_at": now,
        "original_query": "Where is my order?",
    })
    assert encoded["action_details"] == '{"refund":{"amount":25}}'
    assert encoded["knowledge_context"] == '[{"article":"policy"}]'
    assert isinstance(encoded["created_at"], datetime)
    assert encoded["original_query"] == "Where is my order?"

    decoded = vault_db.PostgresVaultDB._deserialize_record(encoded)
    assert decoded["action_details"] == {"refund": {"amount": 25}}
    assert decoded["knowledge_context"] == [{"article": "policy"}]
    assert isinstance(decoded["created_at"], str)


def test_postgres_vault_rejects_cross_tenant_context(monkeypatch):
    monkeypatch.setattr(storage_module, "current_tenant_id", lambda: "tenant-a")
    with pytest.raises(PermissionError, match="does not match"):
        vault_db.PostgresVaultDB._tenant_from_query("tenant_id=eq.tenant-b")


def test_postgres_vault_requires_a_tenant():
    with pytest.raises(RuntimeError, match="tenant"):
        vault_db.PostgresVaultDB._tenant_from_query("")


def test_postgres_vault_rejects_unapproved_filter_fields():
    with pytest.raises(ValueError, match="filter"):
        vault_db.PostgresVaultDB._where("payload->>'x'=eq.value", {})


@pytest.mark.asyncio
async def test_postgres_save_escalation_includes_required_state_and_tenant(monkeypatch):
    monkeypatch.setattr(
        vault_db.PostgresVaultDB,
        "_post",
        lambda self, path, body: _capture_post(path, body),
    )
    client = object.__new__(vault_db.PostgresVaultDB)
    saved = await client.save_escalation({
        "tenant_id": "tenant-123",
        "original_ticket_id": "ticket-456",
        "action_details": {"refund": {"amount": 25}},
        "knowledge_context": [{"article": "policy"}],
        "previous_attempts": [],
    })
    assert saved["tenant_id"] == "tenant-123"
    assert saved["original_ticket_id"] == "ticket-456"
    assert saved["human_status"] == "pending"
    assert saved["reprocess_status"] == "pending"
    assert saved["reprocess_attempts"] == 0
    assert saved["action_details"] == {"refund": {"amount": 25}}


async def _capture_post(path, body):
    assert path == "parwa_escalation_vault"
    assert body["tenant_id"] == "tenant-123"
    assert body["escalation_id"]
    return vault_db.PostgresVaultDB._deserialize_record(body)


def test_postgres_vault_rejects_payload_tenant_override(monkeypatch):
    monkeypatch.setattr(storage_module, "current_tenant_id", lambda: "tenant-a")
    with pytest.raises(PermissionError, match="does not match"):
        vault_db.PostgresVaultDB._tenant_from_query(
            data={"tenant_id": "tenant-b"}
        )


def test_postgres_vault_rejects_conflicting_query_tenants():
    with pytest.raises(PermissionError, match="Conflicting"):
        vault_db.PostgresVaultDB._tenant_from_query(
            "tenant_id=eq.tenant-a&tenant_id=eq.tenant-b"
        )


def test_postgres_vault_rejects_conflicting_tenant_payload_ids():
    from app.core.escalation_vault.vault_db import PostgresVaultDB
    with pytest.raises(PermissionError, match="Conflicting tenant identifiers"):
        PostgresVaultDB._tenant_from_query(
            data={"tenant_id": "tenant-a", "company_id": "tenant-b"}
        )


def test_vault_and_jarvis_share_the_same_restricted_connection_resolver(monkeypatch):
    import types
    import app.core

    expected = (
        "postgresql+psycopg://jarvis_storage_login.ref:derived@"
        "pooler.example:5432/postgres?sslmode=require",
        True,
    )
    package = types.ModuleType("app.core.jarvis_pipeline")
    package.__path__ = []
    storage_module._get_config = lambda: expected
    package.jarvis_storage = storage_module
    monkeypatch.setitem(sys.modules, "app.core.jarvis_pipeline", package)
    monkeypatch.setitem(sys.modules, "app.core.jarvis_pipeline.jarvis_storage", storage_module)
    monkeypatch.setattr(app.core, "jarvis_pipeline", package, raising=False)
    assert vault_db._get_storage_config() == expected
