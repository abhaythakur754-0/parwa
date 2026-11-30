"""SSRF protection for Shopify webhook registration."""

from types import SimpleNamespace

import pytest

from app.api.integrations import _register_shopify_webhook


def test_shopify_registration_uses_pinned_https_and_validated_callback(monkeypatch):
    requests = []
    callbacks = []

    def validate(url):
        callbacks.append(url)
        return url

    def request(method, url, headers=None, payload=None, timeout=10.0, **kwargs):
        requests.append((method, url, headers, payload, timeout))
        return 201, {}, "{}"

    monkeypatch.setattr(
        "app.security.outbound_url.validate_public_https_url",
        validate,
    )
    monkeypatch.setattr(
        "app.security.outbound_url.request_public_https_url",
        request,
    )

    webhook = SimpleNamespace(
        url="https://hooks.parwa.example/shopify",
        events=["ticket.created"],
    )
    integration = {
        "config": {
            "shop_domain": "tenant-store.myshopify.com",
            "access_token": "test-token",
        }
    }

    _register_shopify_webhook(webhook, integration)

    assert callbacks == ["https://hooks.parwa.example/shopify"]
    assert len(requests) == 1
    method, url, headers, payload, timeout = requests[0]
    assert method == "POST"
    assert url == "https://tenant-store.myshopify.com/admin/api/2024-01/webhooks.json"
    assert headers["X-Shopify-Access-Token"] == "test-token"
    assert '"address": "https://hooks.parwa.example/shopify"' in payload
    assert timeout == 10.0


def test_shopify_registration_rejects_private_callback(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "app.security.outbound_url.validate_public_https_url",
        lambda _url: (_ for _ in ()).throw(ValueError("public IP required")),
    )
    monkeypatch.setattr(
        "app.security.outbound_url.request_public_https_url",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    webhook = SimpleNamespace(url="https://127.0.0.1/hook", events=["ticket.created"])
    integration = {
        "config": {
            "shop_domain": "tenant-store.myshopify.com",
            "access_token": "test-token",
        }
    }

    with pytest.raises(ValueError, match="public IP"):
        _register_shopify_webhook(webhook, integration)
    assert calls == []
