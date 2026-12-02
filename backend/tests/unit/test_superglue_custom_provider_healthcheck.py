"""Tests for the explicit authenticated custom-provider health check."""

from app.core import custom_provider_healthcheck


def test_custom_provider_bearer_healthcheck_uses_provider_token(monkeypatch):
    captured = {}

    def fake_request(method, url, headers, **kwargs):
        captured.update(method=method, url=url, headers=headers, kwargs=kwargs)
        return 200, {}, "{}"

    monkeypatch.setattr("app.security.outbound_url.request_public_https_url", fake_request)
    result = custom_provider_healthcheck.verify_custom_provider_credentials(
        "https://api.example.test/v1/me",
        "bearer",
        {"api_key": "test-token"},
    )

    assert result["success"] is True
    assert captured["method"] == "GET"
    assert captured["headers"]["Authorization"] == "Bearer test-token"


def test_custom_provider_api_key_query_is_encoded(monkeypatch):
    captured = {}

    def fake_request(method, url, headers, **kwargs):
        captured["url"] = url
        return 200, {}, "{}"

    monkeypatch.setattr("app.security.outbound_url.request_public_https_url", fake_request)
    result = custom_provider_healthcheck.verify_custom_provider_credentials(
        "https://api.example.test/v1/me?region=us",
        "api_key_query",
        {"api_key": "secret value", "param_name": "token"},
    )

    assert result["success"] is True
    assert "region=us" in captured["url"]
    assert "token=secret+value" in captured["url"]


def test_custom_provider_rejects_plain_http_and_missing_credentials(monkeypatch):
    calls = []

    def fake_request(*args, **kwargs):
        calls.append(args)
        return 200, {}, "{}"

    monkeypatch.setattr("app.security.outbound_url.request_public_https_url", fake_request)
    insecure = custom_provider_healthcheck.verify_custom_provider_credentials(
        "http://api.example.test/me", "bearer", {"api_key": "secret"}
    )
    missing = custom_provider_healthcheck.verify_custom_provider_credentials(
        "https://api.example.test/me", "bearer", {}
    )

    assert insecure["success"] is False
    assert missing["success"] is False
    assert calls == []


def test_custom_provider_does_not_mark_unauthorized_credentials_as_verified(monkeypatch):
    def unauthorized(*args, **kwargs):
        return 401, {}, '{"error":"unauthorized"}'

    monkeypatch.setattr("app.security.outbound_url.request_public_https_url", unauthorized)
    result = custom_provider_healthcheck.verify_custom_provider_credentials(
        "https://api.example.test/v1/me", "bearer", {"api_key": "bad-token"}
    )

    assert result["success"] is False
    assert result["status_code"] == 401