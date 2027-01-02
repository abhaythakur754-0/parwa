"""IntegrationService credential encryption, migration, and OAuth isolation tests."""

import json
from types import SimpleNamespace

import pytest

from app.exceptions import ValidationError
from app.services.integration_service import IntegrationService


class _Query:
    def __init__(self, row):
        self.row = row

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def first(self):
        return self.row


class _DB:
    def __init__(self, row=None):
        self.row = row
        self.flush_count = 0
        self.execute_count = 0
        self.commit_count = 0
        self.added = None

    def query(self, model):
        return _Query(self.row)

    def flush(self):
        self.flush_count += 1

    def add(self, value):
        self.added = value

    def execute(self, statement):
        self.execute_count += 1
        return None

    def commit(self):
        self.commit_count += 1
        return None


def test_oauth_integrations_do_not_return_local_metadata_as_credentials():
    row = SimpleNamespace(
        company_id="tenant-1",
        integration_type="hubspot",
        status="verified",
        settings={"auth_type": "oauth"},
        credentials_encrypted="encrypted-empty-object",
    )
    service = IntegrationService(_DB(row))

    assert service.get_credential_config("tenant-1", "hubspot") is None



def test_unverified_active_integration_credentials_are_not_exposed_to_agent_pipeline(monkeypatch):
    row = SimpleNamespace(
        company_id="tenant-1",
        integration_type="hubspot",
        status="active",
        settings="{}",
        credentials_encrypted="encrypted-provider-token",
    )
    service = IntegrationService(_DB(row))
    monkeypatch.setattr(service, "_load_credentials", lambda _row: {"api_key": "provider-secret"})

    assert service.get_credential_config("tenant-1", "hubspot") is None


def test_successfully_tested_active_integration_credentials_remain_available(monkeypatch):
    row = SimpleNamespace(
        company_id="tenant-1",
        integration_type="hubspot",
        status="active",
        settings=json.dumps({
            "health_check": {
                "success": True,
                "tested_at": "2027-01-02T00:00:00+00:00",
            },
        }),
        credentials_encrypted="encrypted-provider-token",
    )
    service = IntegrationService(_DB(row))
    monkeypatch.setattr(service, "_load_credentials", lambda _row: {"api_key": "provider-secret"})

    assert service.get_credential_config("tenant-1", "hubspot") == {"api_key": "provider-secret"}


def test_explicitly_verified_integration_credentials_remain_available(monkeypatch):
    row = SimpleNamespace(
        company_id="tenant-1",
        integration_type="hubspot",
        status="verified",
        settings="{}",
        credentials_encrypted="encrypted-provider-token",
    )
    service = IntegrationService(_DB(row))
    monkeypatch.setattr(service, "_load_credentials", lambda _row: {"api_key": "provider-secret"})

    assert service.get_credential_config("tenant-1", "hubspot") == {"api_key": "provider-secret"}



def test_legacy_plaintext_credentials_are_reencrypted_on_read(monkeypatch):
    row = SimpleNamespace(
        credentials_encrypted=json.dumps({"api_key": "legacy-secret"}),
    )
    db = _DB(row)
    service = IntegrationService(db)
    encrypted_values = []
    monkeypatch.setattr(
        "app.services.integration_service.encrypt_token",
        lambda value: encrypted_values.append(value) or "fernet:opaque-ciphertext",
    )

    assert service._load_credentials(row) == {"api_key": "legacy-secret"}
    assert row.credentials_encrypted == "fernet:opaque-ciphertext"
    assert encrypted_values == [json.dumps({"api_key": "legacy-secret"})]
    assert db.flush_count == 1


def test_existing_encrypted_credentials_are_not_reencrypted(monkeypatch):
    row = SimpleNamespace(credentials_encrypted="already-encrypted")
    db = _DB(row)
    service = IntegrationService(db)
    monkeypatch.setattr(
        IntegrationService,
        "_parse_json",
        staticmethod(lambda value: {"api_key": "secret"}),
    )

    def unexpected_encrypt(value):
        raise AssertionError("encrypted credentials must not be encrypted again")

    monkeypatch.setattr("app.services.integration_service.encrypt_token", unexpected_encrypt)
    assert service._load_credentials(row) == {"api_key": "secret"}
    assert row.credentials_encrypted == "already-encrypted"
    assert db.flush_count == 0


def test_skipping_validation_keeps_integration_pending(monkeypatch):
    from app.services import integration_service as service_module

    db = _DB()
    service = IntegrationService(db)
    monkeypatch.setattr(
        service_module,
        "get_integration_by_key",
        lambda key: SimpleNamespace(auth_schema=SimpleNamespace(fields=[])),
    )
    monkeypatch.setattr(service_module, "encrypt_token", lambda value: "fernet:opaque-ciphertext")
    monkeypatch.setattr(
        IntegrationService,
        "_to_dict",
        lambda self, integration, mask_credentials=False: {"status": integration.status},
    )

    result = service.create_integration(
        company_id="tenant-1",
        integration_type="hubspot",
        name="HubSpot",
        config={"api_key": "secret"},
        validate=False,
    )

    assert result["status"] == "pending"
    assert db.added.credentials_encrypted == "fernet:opaque-ciphertext"
    assert db.execute_count == 0
    assert db.commit_count == 0



def test_unverified_integration_does_not_trigger_escalation_auto_retry():
    from pathlib import Path

    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/integrations.py").read_text(encoding="utf-8")
    assert 'if integration.get("status") in {"active", "verified"}:' in source



def test_health_check_timestamp_is_only_set_by_an_explicit_test():
    import json
    from datetime import datetime, timezone

    row = SimpleNamespace(
        id="integration-1",
        company_id="tenant-1",
        integration_type="hubspot",
        name="HubSpot",
        status="verified",
        settings=json.dumps({"auth_type": "oauth"}),
        credentials_encrypted=None,
        last_sync=None,
        error_message=None,
        created_at=None,
        updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    service = IntegrationService(_DB(row))

    assert service._to_dict(row)["last_test_at"] is None

    tested_at = datetime(2026, 11, 29, tzinfo=timezone.utc)
    service.record_test_result(row, True, "Credentials accepted", tested_at)
    result = service._to_dict(row)

    assert result["last_test_at"] == tested_at.isoformat()
    assert result["last_test_result"] == "Credentials accepted"
    assert result["last_test_success"] is True



def test_disconnect_state_also_disables_the_tenant_database_context():
    from datetime import timezone

    row = SimpleNamespace(
        company_id="tenant-1",
        name="Warehouse",
        status="verified",
        updated_at=None,
    )
    db = _DB(row)

    assert IntegrationService.set_database_connection_status(
        db, "tenant-1", "Warehouse", "disconnect_pending"
    )
    assert row.status == "disconnect_pending"
    assert row.updated_at is not None
    assert row.updated_at.tzinfo == timezone.utc

    assert IntegrationService.set_database_connection_status(
        db, "tenant-1", "Warehouse", "revocation_failed"
    )
    assert row.status == "revocation_failed"

def test_static_oauth2_connection_is_rejected_before_persistence():
    db = _DB()
    service = IntegrationService(db)

    with pytest.raises(ValidationError, match="OAuth2 authorization"):
        service.create_integration(
            company_id="tenant-1",
            integration_type="salesforce",
            name="Salesforce",
            config={},
            validate=False,
        )

    assert db.added is None


def test_replacing_credentials_moves_verified_connection_back_to_pending(monkeypatch):
    row = SimpleNamespace(
        id="integration-1",
        company_id="tenant-1",
        integration_type="hubspot",
        status="active",
        credentials_encrypted=None,
        settings=json.dumps({"auth_type": "oauth"}),
        error_message="old verification error",
        updated_at=None,
    )
    db = _DB(row)
    service = IntegrationService(db)
    monkeypatch.setattr("app.services.integration_service.encrypt_token", lambda _value: "encrypted")
    monkeypatch.setattr(
        IntegrationService,
        "_to_dict",
        lambda self, integration, mask_credentials=False: {
            "status": integration.status,
            "error_message": integration.error_message,
        },
    )

    result = service.update_integration(
        "integration-1",
        "tenant-1",
        {"credentials_encrypted": {"api_key": "replacement"}},
    )

    assert result["status"] == "pending"
    assert row.status == "pending"
    assert row.error_message is None
    assert json.loads(row.settings) == {}


def test_oauth2_credential_replacement_is_rejected():
    row = SimpleNamespace(
        id="integration-1",
        company_id="tenant-1",
        integration_type="salesforce",
        status="active",
        credentials_encrypted=None,
        settings="{}",
        error_message=None,
        updated_at=None,
    )
    service = IntegrationService(_DB(row))

    with pytest.raises(ValidationError, match="OAuth2 credentials cannot be stored"):
        service.update_integration(
            "integration-1",
            "tenant-1",
            {"credentials_encrypted": {"refresh_token": "static-refresh-token"}},
        )


def test_credential_probe_uses_pinned_https_transport(monkeypatch):
    from app.services import integration_service as service_module

    calls = []

    def safe_request(method, url, headers=None, payload=None, timeout=10.0, **kwargs):
        calls.append((method, url, headers, timeout))
        return 200, {}, '{"user_id":"tenant-user"}'

    monkeypatch.setattr(
        "app.security.outbound_url.request_public_https_url",
        safe_request,
    )
    service = IntegrationService(_DB())

    result = service._test_credentials(
        "hubspot",
        {"api_key": "test-token"},
    )

    assert result["success"] is True
    assert calls and calls[0][0] == "GET"
    assert calls[0][1].startswith("https://api.hubapi.com/")
    assert calls[0][3] == 10.0


def test_credential_probe_rejects_private_dns_destination(monkeypatch):
    import socket
    from app.security import outbound_url

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        ],
    )

    def unexpected_connection(*_args, **_kwargs):
        raise AssertionError("private destination must be rejected before connect")

    monkeypatch.setattr(
        outbound_url,
        "_PinnedHTTPSConnection",
        unexpected_connection,
    )
    service = IntegrationService(_DB())

    result = service._test_credentials(
        "hubspot",
        {"api_key": "test-token"},
    )

    assert result["success"] is False
    assert "public IP" in result["message"]



def test_initial_successful_credential_validation_persists_health_evidence(monkeypatch):
    from app.services import integration_service as service_module
    from app.services.integration_requirements import is_integration_verified
    db = _DB()
    service = IntegrationService(db)
    monkeypatch.setattr(
        service_module, "get_integration_by_key",
        lambda key: SimpleNamespace(auth_schema=SimpleNamespace(fields=[])),
    )
    monkeypatch.setattr(service_module, "encrypt_token", lambda value: "fernet:opaque-ciphertext")
    monkeypatch.setattr(service, "_test_credentials", lambda *_args: {
        "success": True, "message": "Provider credentials accepted",
    })
    monkeypatch.setattr(
        IntegrationService, "_to_dict",
        lambda self, integration, mask_credentials=False: {
            "status": integration.status, "settings": integration.settings,
        },
    )
    result = service.create_integration(
        company_id="tenant-1", integration_type="hubspot", name="HubSpot",
        config={"api_key": "synthetic-test-token"}, validate=True,
    )
    assert result["status"] == "active"
    assert is_integration_verified(db.added) is True
    assert json.loads(db.added.settings)["health_check"]["success"] is True
