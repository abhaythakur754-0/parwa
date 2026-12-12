"""External write operations must not be replayed after ambiguous failures."""

from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.channel_permissions import Channel
from app.core.external_tool_bus import ExternalToolBus, ToolResult


def _ready_bus(monkeypatch, *, db=None):
    bus = ExternalToolBus(db=db)
    monkeypatch.setattr(bus, "is_channel_allowed", lambda *_args: True)
    monkeypatch.setattr(bus, "_check_circuit_breaker", lambda *_args: None)
    monkeypatch.setattr(bus, "_check_rate_limit", lambda *_args: None)
    monkeypatch.setattr(bus, "_record_failure", lambda *_args: None)
    monkeypatch.setattr(bus, "_record_success", lambda *_args: None)
    return bus


@pytest.mark.asyncio
async def test_retry_call_does_not_replay_mutation_by_default(monkeypatch):
    bus = _ready_bus(monkeypatch)
    call_count = 0

    async def timed_out_write():
        nonlocal call_count
        call_count += 1
        raise httpx.ReadTimeout("response timed out after request")

    with pytest.raises(httpx.ReadTimeout):
        await bus._retry_call(
            timed_out_write, "twilio", "tenant-1", max_retries=3,
        )

    assert call_count == 1


@pytest.mark.asyncio
async def test_retry_call_requires_explicit_replay_safety(monkeypatch):
    bus = _ready_bus(monkeypatch)
    call_count = 0

    async def retryable_read():
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise httpx.ReadTimeout("temporary read timeout")
        return "ok"

    monkeypatch.setattr("app.core.external_tool_bus.asyncio.sleep", AsyncMock())
    result = await bus._retry_call(
        retryable_read, "provider", "tenant-1", max_retries=1, retry_safe=True,
    )

    assert result == "ok"
    assert call_count == 2


@pytest.mark.asyncio
async def test_sms_provider_timeout_does_not_fall_back_to_second_send(monkeypatch):
    bus = _ready_bus(monkeypatch, db=object())
    monkeypatch.setattr(bus, "is_channel_configured", lambda _channel: False)
    monkeypatch.setattr(
        bus, "_send_sms_via_provider",
        AsyncMock(side_effect=httpx.ReadTimeout("provider response timed out")),
    )
    env_send = AsyncMock()
    monkeypatch.setattr(bus, "_send_sms_via_env", env_send)

    result = await bus.send_sms("parwa", "tenant-1", "+15551234567", "hello")

    assert result.success is False
    assert result.outcome_ambiguous is True
    assert env_send.await_count == 0


@pytest.mark.asyncio
async def test_email_provider_timeout_does_not_fall_back_to_second_send(monkeypatch):
    bus = _ready_bus(monkeypatch, db=object())
    monkeypatch.setattr(bus, "is_channel_configured", lambda _channel: False)
    monkeypatch.setattr(
        bus, "_send_email_via_provider",
        AsyncMock(side_effect=httpx.ReadTimeout("provider response timed out")),
    )
    env_send = AsyncMock()
    monkeypatch.setattr(bus, "_send_email_via_env", env_send)

    result = await bus.send_email(
        "parwa", "tenant-1", "customer@example.test", "Subject", "Body",
    )

    assert result.success is False
    assert result.outcome_ambiguous is True
    assert env_send.await_count == 0


@pytest.mark.asyncio
async def test_database_provider_can_be_used_without_global_environment_credentials(monkeypatch):
    bus = _ready_bus(monkeypatch, db=object())
    monkeypatch.setattr(bus, "is_channel_configured", lambda _channel: False)
    db_result = ToolResult(
        success=True, channel=Channel.SMS, provider="twilio", message_id="SM123",
    )
    provider_send = AsyncMock(return_value=db_result)
    monkeypatch.setattr(bus, "_send_sms_via_provider", provider_send)
    env_send = AsyncMock()
    monkeypatch.setattr(bus, "_send_sms_via_env", env_send)

    result = await bus.send_sms("parwa", "tenant-1", "+15551234567", "hello")

    assert result is db_result
    provider_send.assert_awaited_once()
    env_send.assert_not_awaited()


def test_tool_result_serializes_ambiguous_outcome():
    result = ToolResult(
        success=False,
        channel=Channel.EMAIL,
        outcome_ambiguous=True,
        error="Check provider delivery status before retrying.",
    )

    assert result.to_dict()["outcome_ambiguous"] is True


def test_provider_result_marks_server_errors_as_ambiguous():
    from app.core.providers.base_provider import ProviderResult

    result = ProviderResult.fail(
        "Provider returned a server error",
        data={"status_code": 503},
    )

    assert result.outcome_ambiguous is True
    assert result.to_dict()["outcome_ambiguous"] is True


@pytest.mark.asyncio
async def test_provider_adapter_ambiguity_reaches_canonical_tool_result(monkeypatch):
    from app.core.providers import ProviderFactory
    from app.core.providers.base_provider import ProviderResult

    bus = _ready_bus(monkeypatch, db=object())

    class Provider:
        async def send_sms(self, **_kwargs):
            return ProviderResult.fail(
                "Twilio SMS request timed out", outcome_ambiguous=True,
            )

    monkeypatch.setattr(
        ProviderFactory,
        "create_from_config",
        AsyncMock(return_value=Provider()),
    )

    result = await bus._send_sms_via_provider(
        "tenant-1", "+15551234567", "hello",
    )

    assert result.success is False
    assert result.outcome_ambiguous is True



@pytest.mark.asyncio
async def test_aws_ses_server_error_is_reported_as_ambiguous_write(monkeypatch):
    import sys
    from types import ModuleType
    from app.core.providers.email_ses import SESEmailProvider

    class FakeClientError(Exception):
        response = {
            "Error": {"Code": "ServiceUnavailable", "Message": "temporary failure"},
            "ResponseMetadata": {"HTTPStatusCode": 503},
        }

    class FakeSESClient:
        def send_email(self, **_kwargs):
            raise FakeClientError("service unavailable")

    boto3_module = ModuleType("boto3")
    boto3_module.client = lambda *_args, **_kwargs: FakeSESClient()
    botocore_module = ModuleType("botocore")
    exceptions_module = ModuleType("botocore.exceptions")
    exceptions_module.ClientError = FakeClientError
    monkeypatch.setitem(sys.modules, "boto3", boto3_module)
    monkeypatch.setitem(sys.modules, "botocore", botocore_module)
    monkeypatch.setitem(sys.modules, "botocore.exceptions", exceptions_module)

    provider = SESEmailProvider()
    result = await provider.send_email(
        "customer@example.test", "Subject", "Body", from_email="sender@example.test",
    )

    assert result.success is False
    assert result.outcome_ambiguous is True


@pytest.mark.asyncio
async def test_outbound_webhook_uses_shared_ssrf_safe_egress(monkeypatch):
    import hashlib
    import hmac

    bus = _ready_bus(monkeypatch)
    calls = []

    def safe_post(url, body, headers, timeout):
        calls.append((url, body, headers, timeout))
        return 204, ""

    monkeypatch.setattr(
        "app.security.outbound_url.post_public_https_url",
        safe_post,
    )
    payload = {"event": "ticket.updated", "ticket_id": "t-1"}

    result = await bus.send_webhook(
        "parwa",
        "tenant-1",
        "https://hooks.example.test/events",
        payload,
        secret="unit-test-secret",
    )

    assert result.success is True
    assert len(calls) == 1
    url, body, headers, timeout = calls[0]
    assert url == "https://hooks.example.test/events"
    assert body == '{"event":"ticket.updated","ticket_id":"t-1"}'
    expected = hmac.new(
        b"unit-test-secret", body.encode("utf-8"), hashlib.sha256,
    ).hexdigest()
    assert headers["X-PARWA-Signature"] == f"sha256={expected}"
    assert timeout == 10.0


@pytest.mark.asyncio
async def test_outbound_webhook_5xx_is_ambiguous_and_records_failure(monkeypatch):
    bus = _ready_bus(monkeypatch)
    successes = []
    failures = []
    monkeypatch.setattr(bus, "_record_success", lambda *args: successes.append(args))
    monkeypatch.setattr(bus, "_record_failure", lambda *args: failures.append(args))
    monkeypatch.setattr(
        "app.security.outbound_url.post_public_https_url",
        lambda *_args: (503, "upstream unavailable"),
    )

    result = await bus.send_webhook(
        "parwa",
        "tenant-1",
        "https://hooks.example.test/events",
        {"event": "ticket.updated"},
    )

    assert result.success is False
    assert result.outcome_ambiguous is True
    assert successes == []
    assert len(failures) == 1


@pytest.mark.asyncio
async def test_outbound_webhook_transport_failure_is_ambiguous(monkeypatch):
    bus = _ready_bus(monkeypatch)

    def failed_post(*_args):
        raise RuntimeError("connection dropped after request")

    monkeypatch.setattr(
        "app.security.outbound_url.post_public_https_url",
        failed_post,
    )

    result = await bus.send_webhook(
        "parwa",
        "tenant-1",
        "https://hooks.example.test/events",
        {"event": "ticket.updated"},
    )

    assert result.success is False
    assert result.outcome_ambiguous is True


@pytest.mark.asyncio
async def test_outbound_webhook_rejects_private_destination(monkeypatch):
    bus = _ready_bus(monkeypatch)

    result = await bus.send_webhook(
        "parwa",
        "tenant-1",
        "https://127.0.0.1:8443/internal",
        {"event": "ticket.updated"},
    )

    assert result.success is False
    assert "public IP" in result.error
    assert result.outcome_ambiguous is False

@pytest.mark.asyncio
async def test_twilio_database_provider_uses_canonical_message_id(monkeypatch):
    from app.core.providers import ProviderFactory
    from app.core.providers.base_provider import ProviderResult

    bus = _ready_bus(monkeypatch, db=object())

    class Provider:
        async def send_sms(self, **_kwargs):
            return ProviderResult.ok(
                "SMS sent",
                data={"message_id": "SM-test-123", "provider": "twilio"},
            )

    monkeypatch.setattr(
        ProviderFactory,
        "create_from_config",
        AsyncMock(return_value=Provider()),
    )

    result = await bus._send_sms_via_provider(
        "tenant-1", "+15551234567", "hello",
    )

    assert result is not None
    assert result.success is True
    assert result.message_id == "SM-test-123"


@pytest.mark.asyncio
async def test_brevo_database_provider_uses_canonical_message_id(monkeypatch):
    from app.core.providers import ProviderFactory
    from app.core.providers.base_provider import ProviderResult

    bus = _ready_bus(monkeypatch, db=object())

    class Provider:
        async def send_email(self, **_kwargs):
            return ProviderResult.ok(
                "Email sent",
                data={"message_id": "brevo-msg-123", "provider": "brevo"},
            )

    monkeypatch.setattr(
        ProviderFactory,
        "create_from_config",
        AsyncMock(return_value=Provider()),
    )

    result = await bus._send_email_via_provider(
        "tenant-1",
        ["customer@example.test"],
        "Subject",
        "Body",
        "",
        None,
        None,
    )

    assert result is not None
    assert result.success is True
    assert result.message_id == "brevo-msg-123"


@pytest.mark.asyncio
async def test_sms_database_dispatch_supports_non_twilio_registered_providers(monkeypatch):
    from app.core.providers import ProviderFactory
    from app.core.providers.base_provider import ProviderResult

    bus = _ready_bus(monkeypatch, db=object())
    tried = []

    class VonageStub:
        async def send_sms(self, **_kwargs):
            return ProviderResult.ok(
                "SMS sent",
                data={"message_id": "vonage-msg-1", "provider": "vonage"},
            )

    async def fake_create_from_config(db, company_id, category, provider_type):
        tried.append((category, provider_type))
        if provider_type == "twilio":
            raise ValueError("No active configuration for sms/twilio")
        if provider_type == "vonage":
            return VonageStub()
        raise ValueError("unexpected")

    monkeypatch.setattr(ProviderFactory, "create_from_config", fake_create_from_config)

    result = await bus._send_sms_via_provider("tenant-1", "+15551234567", "hello")

    assert result is not None
    assert result.success is True
    assert result.provider == "vonage"
    assert result.message_id == "vonage-msg-1"
    assert tried == [("sms", "twilio"), ("sms", "vonage")]


@pytest.mark.asyncio
async def test_email_database_dispatch_supports_non_brevo_registered_providers(monkeypatch):
    from app.core.providers import ProviderFactory
    from app.core.providers.base_provider import ProviderResult

    bus = _ready_bus(monkeypatch, db=object())
    tried = []

    class SendGridStub:
        async def send_email(self, **_kwargs):
            return ProviderResult.ok(
                "Email sent",
                data={"message_id": "sg-msg-42", "provider": "sendgrid"},
            )

    async def fake_create_from_config(db, company_id, category, provider_type):
        tried.append((category, provider_type))
        if provider_type == "sendgrid":
            return SendGridStub()
        raise ValueError(f"No active configuration for {category}/{provider_type}")

    monkeypatch.setattr(ProviderFactory, "create_from_config", fake_create_from_config)

    result = await bus._send_email_via_provider(
        "tenant-1",
        ["customer@example.test"],
        "Subject",
        "Body",
        "",
        None,
        None,
    )

    assert result is not None
    assert result.success is True
    assert result.provider == "sendgrid"
    assert result.message_id == "sg-msg-42"
    assert tried[:2] == [("email", "brevo"), ("email", "sendgrid")]


@pytest.mark.asyncio
async def test_outbound_webhook_non_2xx_populates_error_message(monkeypatch):
    bus = _ready_bus(monkeypatch)
    monkeypatch.setattr(
        "app.security.outbound_url.post_public_https_url",
        lambda *_args: (502, "bad gateway"),
    )

    result = await bus.send_webhook(
        "parwa",
        "tenant-1",
        "https://hooks.example.test/events",
        {"event": "ticket.updated"},
    )

    assert result.success is False
    assert result.outcome_ambiguous is True
    assert "HTTP 502" in result.error


