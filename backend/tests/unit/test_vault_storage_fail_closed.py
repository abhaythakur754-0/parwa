"""Production escalation-vault storage must be durable and use service_role."""
import base64
import importlib.util
import json
from pathlib import Path

import pytest

MODULE = (
    Path(__file__).resolve().parents[2]
    / "app" / "core" / "escalation_vault" / "vault_db.py"
)
spec = importlib.util.spec_from_file_location("parwa_vault_db_test", MODULE)
vault_db = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(vault_db)


def reset(monkeypatch):
    vault_db.reset_vault_db()
    monkeypatch.setattr(vault_db, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(vault_db, "SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setattr(vault_db, "IS_PRODUCTION", True)


def legacy_jwt(role):
    payload = base64.urlsafe_b64encode(
        json.dumps({"role": role}).encode()
    ).decode().rstrip("=")
    return f"header.{payload}.signature"


def test_production_vault_fails_closed_without_server_key(monkeypatch):
    reset(monkeypatch)
    with pytest.raises(RuntimeError, match="refusing in-memory fallback"):
        vault_db.get_vault_db()
    assert vault_db._vault_db_instance is None


def test_production_vault_uses_service_role_not_anon(monkeypatch):
    reset(monkeypatch)
    key = legacy_jwt("service_role")
    monkeypatch.setattr(vault_db, "SUPABASE_SERVICE_ROLE_KEY", key)
    monkeypatch.setattr(
        vault_db, "SUPABASE_ANON_KEY", legacy_jwt("anon"), raising=False
    )
    client = vault_db.get_vault_db()
    assert isinstance(client, vault_db.SupabaseVaultDB)
    assert client._headers["apikey"] == key
    assert client._headers["Authorization"] == f"Bearer {key}"
    assert client._headers["apikey"] != vault_db.SUPABASE_ANON_KEY


def test_production_vault_rejects_anon_jwt_as_service_role(monkeypatch):
    reset(monkeypatch)
    monkeypatch.setattr(vault_db, "SUPABASE_SERVICE_ROLE_KEY", legacy_jwt("anon"))
    with pytest.raises(RuntimeError, match="valid SUPABASE_SERVICE_ROLE_KEY"):
        vault_db.get_vault_db()


def test_supabase_secret_key_is_sent_as_apikey_only(monkeypatch):
    reset(monkeypatch)
    secret_key = "sb_secret_" + "x" * 32
    monkeypatch.setattr(vault_db, "SUPABASE_SERVICE_ROLE_KEY", secret_key)
    client = vault_db.get_vault_db()
    assert isinstance(client, vault_db.SupabaseVaultDB)
    assert client._headers["apikey"] == secret_key
    assert "Authorization" not in client._headers


def test_supabase_secret_key_format_accepted_and_publishable_rejected():
    assert vault_db._is_server_privileged_key("sb_secret_" + "x" * 32)
    assert not vault_db._is_server_privileged_key("sb_publishable_" + "x" * 32)


def test_nonproduction_can_use_in_memory(monkeypatch):
    reset(monkeypatch)
    monkeypatch.setattr(vault_db, "IS_PRODUCTION", False)
    assert isinstance(vault_db.get_vault_db(), vault_db.InMemoryVaultDB)

@pytest.mark.asyncio
async def test_supabase_save_escalation_generates_id_and_persists_full_state(monkeypatch):
    backend = object.__new__(vault_db.SupabaseVaultDB)
    captured = {}

    async def fake_post(path, body):
        captured["path"] = path
        captured["body"] = body
        return body

    monkeypatch.setattr(backend, "_post", fake_post)
    saved = await backend.save_escalation(
        {
            "tenant_id": "tenant-123",
            "original_ticket_id": "ticket-456",
            "action_details": {"refund": {"amount": 25}},
            "knowledge_context": [{"article": "policy"}],
            "previous_attempts": [],
        }
    )

    body = captured["body"]
    assert captured["path"] == "parwa_escalation_vault"
    assert body["escalation_id"]
    assert body["tenant_id"] == "tenant-123"
    assert body["original_ticket_id"] == "ticket-456"
    assert body["human_status"] == "pending"
    assert body["reprocess_status"] == "pending"
    assert body["reprocess_attempts"] == 0
    assert body["crm_status"] == "pending"
    assert body["action_details"] == json.dumps({"refund": {"amount": 25}})
    assert body["knowledge_context"] == json.dumps([{"article": "policy"}])
    assert body["previous_attempts"] == "[]"
    assert saved["escalation_id"] == body["escalation_id"]
    assert body["created_at"] and body["updated_at"]


def test_supabase_vault_deserializes_json_text_fields():
    decoded = vault_db.SupabaseVaultDB._deserialize_record(
        {
            "action_details": '{"refund": {"amount": 25}}',
            "knowledge_context": '[{"article": "policy"}]',
            "reprocess_technique_log": "[]",
            "crm_response": '{"ok": true}',
            "original_query": "Where is my order?",
        }
    )

    assert decoded["action_details"] == {"refund": {"amount": 25}}
    assert decoded["knowledge_context"] == [{"article": "policy"}]
    assert decoded["reprocess_technique_log"] == []
    assert decoded["crm_response"] == {"ok": True}
    assert decoded["original_query"] == "Where is my order?"

