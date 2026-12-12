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


def test_builder_url_uses_runtime_default_when_not_configured(monkeypatch):
    from app.core import remote_builder_client

    monkeypatch.delenv("BUILDER_SERVICE_URL", raising=False)
    monkeypatch.delenv("BUILDER_API_URL", raising=False)

    assert get_builder_url() == remote_builder_client.DEFAULT_BUILDER_URL

from unittest.mock import AsyncMock, patch


@pytest.mark.asyncio
async def test_ambiguous_builder_failure_is_never_retried(monkeypatch):
    from app.core import remote_builder_client

    call = AsyncMock(
        side_effect=remote_builder_client.RemoteBuilderError(
            "Builder timed out",
            outcome_ambiguous=True,
        )
    )
    monkeypatch.setattr(remote_builder_client, "call_remote_builder", call)

    with pytest.raises(remote_builder_client.RemoteBuilderError):
        await remote_builder_client.build_agent_with_fallback(
            tenant_id="tenant-a",
            kb_context="test",
            capability="refund_processing",
            max_retries=2,
        )

    assert call.await_count == 1


@pytest.mark.asyncio
async def test_builder_http_5xx_is_marked_ambiguous(monkeypatch):
    import httpx
    from app.core import remote_builder_client

    url = "https://builder.example/api/build"
    monkeypatch.setattr(remote_builder_client, "get_builder_url", lambda: "https://builder.example")
    monkeypatch.setattr(remote_builder_client, "_builder_headers", lambda: {"X-API-Key": "test-key"})
    response = httpx.Response(
        503,
        text="service unavailable",
        request=httpx.Request("POST", url),
    )
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)

    with patch("httpx.AsyncClient", return_value=client):
        with pytest.raises(remote_builder_client.RemoteBuilderError) as exc:
            await remote_builder_client.call_remote_builder(
                tenant_id="tenant-a",
                kb_context="test",
                capability="refund_processing",
            )

    assert exc.value.outcome_ambiguous is True
    assert exc.value.retryable is False


@pytest.mark.asyncio
async def test_builder_http_429_is_explicitly_retryable(monkeypatch):
    import httpx
    from app.core import remote_builder_client

    url = "https://builder.example/api/build"
    monkeypatch.setattr(remote_builder_client, "get_builder_url", lambda: "https://builder.example")
    monkeypatch.setattr(remote_builder_client, "_builder_headers", lambda: {"X-API-Key": "test-key"})
    response = httpx.Response(
        429,
        text="rate limited",
        request=httpx.Request("POST", url),
    )
    client = AsyncMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)

    with patch("httpx.AsyncClient", return_value=client):
        with pytest.raises(remote_builder_client.RemoteBuilderError) as exc:
            await remote_builder_client.call_remote_builder(
                tenant_id="tenant-a",
                kb_context="test",
                capability="refund_processing",
            )

    assert exc.value.outcome_ambiguous is False
    assert exc.value.retryable is True

