import json
import socket

import pytest

from app.security import custom_connector_credentials as credentials
from app.security import outbound_url
from app.core.react_tools.custom_connector_client import _build_action_url, _substitute_path


def test_auth_config_is_encrypted_and_round_trips(monkeypatch):
    stored = {}

    def fake_encrypt(value):
        stored["plaintext"] = value
        return "gAAAAA.encrypted"

    monkeypatch.setattr(credentials, "encrypt_token", fake_encrypt)
    monkeypatch.setattr(credentials, "decrypt_token", lambda _value: stored["plaintext"])

    config = {"api_key": "do-not-store-me", "region": "test"}
    ciphertext = credentials.encrypt_auth_config(config)

    assert "do-not-store-me" not in ciphertext
    assert credentials.decrypt_auth_config(ciphertext) == (config, False)


def test_legacy_plaintext_auth_config_is_identified_for_migration():
    config = {"api_key": "legacy-key"}
    decoded, is_legacy = credentials.decrypt_auth_config(json.dumps(config))
    assert decoded == config
    assert is_legacy is True


def test_unreadable_ciphertext_fails_closed(monkeypatch):
    monkeypatch.setattr(credentials, "decrypt_token", lambda _value: None)
    with pytest.raises(ValueError, match="could not be decrypted"):
        credentials.decrypt_auth_config("gAAAAA.invalid")


@pytest.mark.parametrize(
    "url",
    [
        "http://api.example.com/v1",
        "https://127.0.0.1/v1",
        "https://10.0.0.8/v1",
        "https://metadata.google.internal/computeMetadata",
        "https://api.example.com:8443/v1",
    ],
)
def test_connector_request_rejects_unsafe_url_before_connect(url, monkeypatch):
    def unexpected_dns(*_args, **_kwargs):
        raise AssertionError("unsafe URL should be rejected before DNS")

    monkeypatch.setattr(socket, "getaddrinfo", unexpected_dns)
    with pytest.raises(ValueError):
        outbound_url.request_public_https_url("GET", url)


def test_request_uses_checked_ip_and_does_not_follow_redirects(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ],
    )
    captured = {"requests": 0}

    class FakeResponse:
        status = 302

        def read(self, limit):
            captured["read_limit"] = limit
            return b"redirect"

        def getheaders(self):
            return [("Location", "http://127.0.0.1/")]

    class FakeConnection:
        def __init__(self, host, port, address, timeout):
            captured.update(host=host, port=port, address=address)

        def request(self, method, path, body, headers):
            captured["requests"] += 1
            captured.update(method=method, path=path, headers=headers)

        def getresponse(self):
            return FakeResponse()

        def close(self):
            pass

    monkeypatch.setattr(outbound_url, "_PinnedHTTPSConnection", FakeConnection)
    status, response_headers, body = outbound_url.request_public_https_url(
        "GET",
        "https://api.example.com/v1/items",
        headers={"Host": "127.0.0.1"},
    )

    assert status == 302
    assert response_headers["location"] == "http://127.0.0.1/"
    assert body == "redirect"
    assert captured["address"] == "93.184.216.34"
    assert captured["requests"] == 1
    assert captured["headers"]["Host"] == "api.example.com"


def test_request_rejects_oversized_response(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ],
    )

    class FakeResponse:
        status = 200

        def read(self, limit):
            return b"x" * limit

        def getheaders(self):
            return []

    class FakeConnection:
        def __init__(self, *_args, **_kwargs):
            pass

        def request(self, *_args, **_kwargs):
            pass

        def getresponse(self):
            return FakeResponse()

        def close(self):
            pass

    monkeypatch.setattr(outbound_url, "_PinnedHTTPSConnection", FakeConnection)
    with pytest.raises(ValueError, match="size limit"):
        outbound_url.request_public_https_url(
            "GET",
            "https://api.example.com/data",
            max_response_bytes=16,
        )


def test_action_path_cannot_override_host_or_escape_base():
    assert _build_action_url(
        "https://api.example.com/v1",
        "/orders/42",
    ) == "https://api.example.com/v1/orders/42"

    with pytest.raises(ValueError):
        _build_action_url("https://api.example.com/v1", "https://127.0.0.1/secret")
    with pytest.raises(ValueError):
        _build_action_url("https://api.example.com/v1", "../admin")


def test_path_parameters_are_url_encoded():
    assert _substitute_path("/orders/{order_id}", {"order_id": "a/b"}) == "/orders/a%2Fb"


def test_connector_test_endpoint_cannot_send_credentials_to_another_host(monkeypatch):
    from app.services import custom_connector_service

    service = custom_connector_service.CustomConnectorService(db=None)
    requests = []
    monkeypatch.setattr(
        custom_connector_service,
        "validate_public_https_url",
        lambda url, allowed_ports=None: url,
    )
    monkeypatch.setattr(
        custom_connector_service,
        "request_public_https_url",
        lambda *args, **kwargs: requests.append((args, kwargs)) or (200, {}, "ok"),
    )

    result = service._test_connector_connection(
        "https://api.example.com",
        "bearer",
        {"api_key": "must-not-leak"},
        "https://attacker.example/collect",
    )

    assert result["success"] is False
    assert requests == []


def test_connector_test_endpoint_can_use_same_provider_host(monkeypatch):
    from app.services import custom_connector_service

    service = custom_connector_service.CustomConnectorService(db=None)
    requests = []
    monkeypatch.setattr(
        custom_connector_service,
        "validate_public_https_url",
        lambda url, allowed_ports=None: url,
    )
    monkeypatch.setattr(
        custom_connector_service,
        "request_public_https_url",
        lambda *args, **kwargs: requests.append((args, kwargs)) or (204, {}, ""),
    )

    result = service._test_connector_connection(
        "https://api.example.com/v1",
        "bearer",
        {"api_key": "provider-key"},
        "https://api.example.com/health",
    )

    assert result["success"] is True
    assert len(requests) == 1


def test_openapi_url_import_uses_safe_request_and_rejects_query_strings(monkeypatch):
    from app.services import openapi_importer_service

    requests = []
    spec = {
        "openapi": "3.0.0",
        "info": {"title": "Example API", "version": "1.0"},
        "servers": [{"url": "https://api.example.com/v1"}],
        "paths": {"/items": {"get": {"responses": {"200": {"description": "OK"}}}}},
    }

    monkeypatch.setattr(
        openapi_importer_service,
        "request_public_https_url",
        lambda method, url, **kwargs: (
            requests.append((method, url, kwargs))
            or (200, {"content-type": "application/json"}, json.dumps(spec))
        ),
    )

    importer = openapi_importer_service.OpenAPIImporterService()
    result = importer.import_from_url("https://api.example.com/openapi.json")

    assert result["name"] == "Example API"
    assert requests[0][0] == "GET"
    assert requests[0][2]["max_response_bytes"] == 2 * 1024 * 1024

    with pytest.raises(ValueError, match="query parameters"):
        importer.import_from_url("https://api.example.com/openapi.json?token=secret")
    assert len(requests) == 1


def test_action_path_rejects_encoded_parent_segments():
    with pytest.raises(ValueError):
        _build_action_url("https://api.example.com/v1", "/%252e%252e/admin")



def test_connector_lookup_scopes_linked_integration_to_same_tenant(monkeypatch):
    from types import SimpleNamespace

    from app.services import custom_connector_service
    from database.models.integration import Integration, RESTConnector

    connector = SimpleNamespace(
        id="connector-a",
        integration_id="integration-a",
        company_id="tenant-a",
        base_url="https://api.example.com",
        auth_type="bearer",
        auth_config_encrypted="encrypted",
        created_at=None,
        updated_at=None,
        is_active=True,
    )
    integration = SimpleNamespace(
        id="integration-a",
        company_id="tenant-a",
        integration_type="custom",
        name="Example",
        status="active",
        settings="{}",
        error_message=None,
        created_at=None,
        updated_at=None,
    )

    class FakeQuery:
        def __init__(self, model):
            self.model = model
            self.filters = []

        def filter(self, *criteria):
            self.filters.extend(criteria)
            return self

        def first(self):
            return connector if self.model is RESTConnector else integration

    class FakeDB:
        def __init__(self):
            self.queries = []

        def query(self, model):
            query = FakeQuery(model)
            self.queries.append(query)
            return query

    db = FakeDB()
    monkeypatch.setattr(
        custom_connector_service,
        "decrypt_auth_config",
        lambda _value: ({}, False),
    )

    result = custom_connector_service.CustomConnectorService(db).get_connector(
        "connector-a",
        "tenant-a",
    )

    assert result["id"] == "integration-a"
    assert any("rest_connectors.company_id" in str(item) for item in db.queries[0].filters)
    assert any("integrations.company_id" in str(item) for item in db.queries[1].filters)



def test_custom_connector_and_integrations_api_masks_nested_access_keys():
    from app.services.custom_connector_service import CustomConnectorService
    from app.services.integration_service import _mask_config as mask_integration_config

    config = {
        "region": "ap-south-1",
        "access_key_id": "AKIA123456789",
        "nested": {
            "Authorization": "Bearer secret-token",
            "items": [{"privateKey": "private-key-value"}],
        },
    }

    custom_masked = CustomConnectorService._mask_config(config)
    integration_masked = mask_integration_config(config)

    for masked in (custom_masked, integration_masked):
        assert masked["region"] == "ap-south-1"
        assert masked["access_key_id"] == "AKIA****"
        assert masked["nested"]["Authorization"] == "Bear****"
        assert masked["nested"]["items"][0]["privateKey"] == "priv****"
