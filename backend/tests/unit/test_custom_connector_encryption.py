"""Custom connector credential encryption and legacy migration tests."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.custom_connector_service import load_connector_auth_config


def _load_real_token_encryption():
    source = Path(__file__).resolve().parents[2] / "shared" / "utils" / "token_encryption.py"
    spec = importlib.util.spec_from_file_location("_custom_connector_real_token_encryption", source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _use_real_token_encryption(monkeypatch):
    module = _load_real_token_encryption()
    monkeypatch.setattr("app.services.custom_connector_service.encrypt_token", module.encrypt_token)
    monkeypatch.setattr("app.services.custom_connector_service.decrypt_token", module.decrypt_token)
    return module


class _DB:
    def __init__(self):
        self.flush_count = 0
    def flush(self):
        self.flush_count += 1


def test_connector_auth_config_decrypts_fernet_without_mutating_row(monkeypatch):
    token_encryption = _use_real_token_encryption(monkeypatch)
    payload = {"api_key": "new-secret", "header_name": "X-Key"}
    encrypted = token_encryption.encrypt_token(json.dumps(payload))
    connector = SimpleNamespace(auth_config_encrypted=encrypted)
    db = _DB()
    assert load_connector_auth_config(connector, db) == payload
    assert connector.auth_config_encrypted == encrypted
    assert db.flush_count == 0


def test_legacy_plaintext_json_connector_config_is_reencrypted_on_read(monkeypatch):
    token_encryption = _use_real_token_encryption(monkeypatch)
    payload = {"api_key": "legacy-secret"}
    connector = SimpleNamespace(auth_config_encrypted=json.dumps(payload))
    db = _DB()
    assert load_connector_auth_config(connector, db) == payload
    assert connector.auth_config_encrypted != json.dumps(payload)
    assert json.loads(token_encryption.decrypt_token(connector.auth_config_encrypted)) == payload
    assert db.flush_count == 1


def test_corrupt_fernet_connector_config_fails_closed(monkeypatch):
    _use_real_token_encryption(monkeypatch)
    connector = SimpleNamespace(auth_config_encrypted="gAAAAA-corrupt-token")
    db = _DB()
    with pytest.raises(ValueError, match="cannot be decrypted"):
        load_connector_auth_config(connector, db)
    assert connector.auth_config_encrypted == "gAAAAA-corrupt-token"
    assert db.flush_count == 0


def test_non_object_connector_config_fails_closed(monkeypatch):
    _use_real_token_encryption(monkeypatch)
    connector = SimpleNamespace(auth_config_encrypted=json.dumps(["not", "an", "object"]))
    db = _DB()
    with pytest.raises(ValueError, match="JSON object"):
        load_connector_auth_config(connector, db)
    assert db.flush_count == 0


class _Query:
    def __init__(self, db, model):
        self.db = db
        self.model = model
    def filter(self, *conditions):
        return self
    def first(self):
        return next((obj for obj in self.db.objects if isinstance(obj, self.model)), None)


class _ServiceDB(_DB):
    def __init__(self):
        super().__init__()
        self.objects = []
    def add(self, obj):
        self.objects.append(obj)
    def query(self, model):
        return _Query(self, model)
    def flush(self):
        super().flush()
        from database.models.integration import Integration, RESTConnector
        for obj in self.objects:
            if isinstance(obj, Integration) and not obj.id:
                obj.id = "integration-test-id"
            elif isinstance(obj, RESTConnector) and not obj.id:
                obj.id = "connector-test-id"


def _use_real_service_encryption(monkeypatch):
    from cryptography.fernet import Fernet
    token_encryption = _load_real_token_encryption()
    fernet = Fernet(Fernet.generate_key())
    monkeypatch.setattr(token_encryption, "get_fernet", lambda: fernet)
    monkeypatch.setattr("app.services.custom_connector_service.encrypt_token", token_encryption.encrypt_token)
    monkeypatch.setattr("app.services.custom_connector_service.decrypt_token", token_encryption.decrypt_token)
    from app.security import custom_connector_credentials
    monkeypatch.setattr(custom_connector_credentials, "encrypt_token", token_encryption.encrypt_token)
    monkeypatch.setattr(custom_connector_credentials, "decrypt_token", token_encryption.decrypt_token)
    return token_encryption


def test_create_connector_persists_only_fernet_credentials(monkeypatch):
    from app.services.custom_connector_service import CustomConnectorService
    from database.models.integration import Integration, RESTConnector
    token_encryption = _use_real_service_encryption(monkeypatch)
    db = _ServiceDB()
    service = CustomConnectorService(db)
    monkeypatch.setattr(
        "app.services.custom_connector_service.validate_public_https_url",
        lambda url, allowed_ports=(443,): url,
    )
    service._test_connector_connection = lambda **kwargs: {"success": True}
    payload = {"api_key": "create-secret-value", "header_name": "X-Key"}
    result = service.create_connector(
        company_id="tenant-create", name="Test CRM", base_url="https://crm.example.test",
        auth_type="api_key_header", auth_config=payload,
        actions=[{"method": "GET", "name": "list_items", "path": "/items"}],
    )
    integration = next(obj for obj in db.objects if isinstance(obj, Integration))
    connector = next(obj for obj in db.objects if isinstance(obj, RESTConnector))
    assert integration.credentials_encrypted.startswith("gAAAAA")
    assert connector.auth_config_encrypted.startswith("gAAAAA")
    assert integration.credentials_encrypted == connector.auth_config_encrypted
    assert json.loads(token_encryption.decrypt_token(integration.credentials_encrypted)) == payload
    assert json.loads(token_encryption.decrypt_token(connector.auth_config_encrypted)) == payload
    assert result["auth_config"]["api_key"] == "crea****"


def test_update_connector_replaces_both_credential_copies_with_fernet(monkeypatch):
    from datetime import datetime, timezone
    from app.services.custom_connector_service import CustomConnectorService
    from database.models.integration import Integration, RESTConnector
    token_encryption = _use_real_service_encryption(monkeypatch)
    db = _ServiceDB()
    old_payload = {"api_key": "old-secret-value"}
    old_ciphertext = token_encryption.encrypt_token(json.dumps(old_payload))
    integration = Integration(
        id="integration-test-id", company_id="tenant-update",
        integration_type="custom_custom", name="Test CRM", status="active",
        credentials_encrypted=old_ciphertext, settings=json.dumps({"actions": []}),
        created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc),
    )
    connector = RESTConnector(
        id="connector-test-id", company_id="tenant-update", integration_id=integration.id,
        base_url="https://crm.example.test", auth_type="bearer",
        auth_config_encrypted=old_ciphertext, headers="{}", is_active=True,
        created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc),
    )
    db.objects.extend([integration, connector])
    service = CustomConnectorService(db)
    service.update_connector(
        connector_id=connector.id, company_id="tenant-update",
        updates={"auth_config": {"api_key": "updated-secret-value"}},
    )
    expected = json.dumps({"api_key": "updated-secret-value"})
    assert integration.credentials_encrypted.startswith("gAAAAA")
    assert connector.auth_config_encrypted == integration.credentials_encrypted
    assert json.loads(token_encryption.decrypt_token(integration.credentials_encrypted)) == json.loads(expected)
    assert json.loads(token_encryption.decrypt_token(connector.auth_config_encrypted)) == json.loads(expected)
