"""Configuration safety tests for the remote Builder client."""

import pytest

from app.core.remote_builder_client import get_builder_url


def test_builder_service_url_takes_precedence(monkeypatch):
    monkeypatch.setenv("BUILDER_SERVICE_URL", "https://builder.internal.example/")
    monkeypatch.setenv("BUILDER_API_URL", "https://builder-alias.example")

    assert get_builder_url() == "https://builder.internal.example"


def test_builder_api_url_is_accepted_as_compatibility_alias(monkeypatch):
    monkeypatch.delenv("BUILDER_SERVICE_URL", raising=False)
    monkeypatch.setenv("BUILDER_API_URL", "https://builder.example/")

    assert get_builder_url() == "https://builder.example"


def test_builder_url_fails_closed_when_not_configured(monkeypatch):
    monkeypatch.delenv("BUILDER_SERVICE_URL", raising=False)
    monkeypatch.delenv("BUILDER_API_URL", raising=False)

    with pytest.raises(RuntimeError, match="BUILDER_SERVICE_URL"):
        get_builder_url()
