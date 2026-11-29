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
