"""Contracts for OSS-compatible tenant isolation in Superglue."""

from types import SimpleNamespace

import pytest

from app.core.superglue_client import namespaced_system_id
from app.core.superglue_tenant_accounts import _set_tenant_context


class _FakeDB:
    def __init__(self, dialect):
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name=dialect))
        self.calls = []

    def execute(self, statement, params):
        self.calls.append((str(statement), params))


def test_superglue_system_id_is_stable_and_unique_per_tenant():
    assert namespaced_system_id("hubspot", "tenant-a") == "tenant_tenant-a__hubspot"
    assert namespaced_system_id("hubspot", "tenant-a") == namespaced_system_id("hubspot", "tenant-a")
    assert namespaced_system_id("hubspot", "tenant-a") != namespaced_system_id("hubspot", "tenant-b")


def test_superglue_system_id_accepts_own_namespace_and_rejects_other_tenant():
    assert namespaced_system_id("tenant_tenant-a__hubspot", "tenant-a") == "tenant_tenant-a__hubspot"
    with pytest.raises(ValueError, match="different tenant"):
        namespaced_system_id("tenant_tenant-b__hubspot", "tenant-a")


def test_tenant_context_is_set_for_rls_protected_database_lookup():
    db = _FakeDB("postgresql")
    _set_tenant_context(db, "tenant-123")

    assert len(db.calls) == 1
    sql, params = db.calls[0]
    assert "app.current_tenant_id" in sql
    assert params == {"tenant_id": "tenant-123"}


def test_sqlite_does_not_execute_postgres_rls_context_statement():
    db = _FakeDB("sqlite")
    _set_tenant_context(db, "tenant-123")
    assert db.calls == []


def test_superglue_call_queue_payload_encryption_round_trips():
    import importlib.util
    import json
    from pathlib import Path

    # backend/tests/conftest.py stubs shared.utils.token_encryption for most
    # tests. Load the actual source module so this tests real Fernet encryption.
    module_path = (
        Path(__file__).resolve().parents[2]
        / "shared"
        / "utils"
        / "token_encryption.py"
    )
    spec = importlib.util.spec_from_file_location(
        "_parwa_real_token_encryption", module_path
    )
    assert spec is not None and spec.loader is not None
    token_encryption = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(token_encryption)

    payload = {"customer_email": "customer@example.com", "ticket_id": "ticket-123"}
    serialized = json.dumps(payload)
    encrypted = token_encryption.encrypt_token(serialized)
    assert encrypted
    assert encrypted != serialized
    assert json.loads(token_encryption.decrypt_token(encrypted)) == payload



@pytest.mark.asyncio
async def test_tenant_account_is_provisioned_with_admin_key_and_encrypted_at_rest(monkeypatch):
    from app.core import superglue_tenant_accounts
    from database.models.integration import SuperglueTenantAccount

    class _Query:
        def __init__(self, db):
            self.db = db

        def filter(self, *conditions):
            return self

        def first(self):
            return self.db.row

    class _DB(_FakeDB):
        def __init__(self):
            super().__init__("sqlite")
            self.row = None
            self.commits = 0

        def query(self, model):
            assert model is SuperglueTenantAccount
            return _Query(self)

        def add(self, row):
            self.row = row

        def commit(self):
            self.commits += 1

        def refresh(self, row):
            assert row is self.row

        def rollback(self):
            self.row = None

    class _Response:
        status_code = 201

        def json(self):
            return {
                "data": {
                    "serviceAccount": {"id": "svc-account-tenant-a"},
                    "apiKey": "customer-service-account-key",
                },
            }

    class _Client:
        def __init__(self, **kwargs):
            self.calls = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, **kwargs):
            self.calls.append((url, kwargs))
            return _Response()

    client = _Client()
    monkeypatch.setattr(superglue_tenant_accounts.superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        superglue_tenant_accounts.superglue_client,
        "_get_config",
        lambda: ("https://sg.test/sgapi", "superglue-admin-key"),
    )
    monkeypatch.setattr(
        superglue_tenant_accounts.superglue_client,
        "_session_headers",
        lambda: {"x-session-id": "parwa-test"},
    )
    monkeypatch.setattr(superglue_tenant_accounts.httpx, "AsyncClient", lambda **kwargs: client)
    monkeypatch.setattr(
        superglue_tenant_accounts,
        "encrypt_token",
        lambda value: "encrypted:" + value,
    )
    monkeypatch.setattr(
        superglue_tenant_accounts,
        "decrypt_token",
        lambda value: value.removeprefix("encrypted:"),
    )

    db = _DB()
    result = await superglue_tenant_accounts.get_or_create_tenant_account(db, "tenant-a")

    assert result == {
        "success": True,
        "api_key": "customer-service-account-key",
        "service_account_id": "svc-account-tenant-a",
    }
    assert db.commits == 1
    assert db.row.company_id == "tenant-a"
    assert db.row.service_account_id == "svc-account-tenant-a"
    assert db.row.api_key_encrypted == "encrypted:customer-service-account-key"
    assert db.row.api_key_encrypted != result["api_key"]
    assert client.calls[0][0] == "https://sg.test/sgapi/v1/service-accounts"
    assert client.calls[0][1]["headers"]["Authorization"] == "Bearer superglue-admin-key"
    assert client.calls[0][1]["json"] == {"name": "PARWA tenant tenant-a"}
    assert superglue_tenant_accounts.get_tenant_api_key(db, "tenant-a") == result["api_key"]


@pytest.mark.asyncio
async def test_tenant_account_provisioning_fails_closed_when_superglue_rejects_it(monkeypatch):
    from app.core import superglue_tenant_accounts

    class _Query:
        def filter(self, *conditions):
            return self

        def first(self):
            return None

    class _DB(_FakeDB):
        def __init__(self):
            super().__init__("sqlite")

        def query(self, model):
            return _Query()

        def rollback(self):
            pass

    class _Response:
        status_code = 404

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, **kwargs):
            return _Response()

    monkeypatch.setattr(superglue_tenant_accounts.superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        superglue_tenant_accounts.superglue_client,
        "_get_config",
        lambda: ("https://sg.test/sgapi", "superglue-admin-key"),
    )
    monkeypatch.setattr(superglue_tenant_accounts.httpx, "AsyncClient", lambda **kwargs: _Client())

    result = await superglue_tenant_accounts.get_or_create_tenant_account(_DB(), "tenant-a")

    assert result["success"] is False
    assert "HTTP 404" in result["error"]
    assert "api_key" not in result
