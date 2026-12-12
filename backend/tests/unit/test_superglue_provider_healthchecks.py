"""Regression tests for authenticated checks exposed by the integrations dashboard."""

import base64
import smtplib

import pytest

from app.api.superglue_systems import (
    _normalize_razorpay_credentials,
    _provider_test_catalog_key,
)
from app.security import outbound_url
from app.services.integration_service import IntegrationService


def test_dashboard_smtp_alias_uses_the_existing_smtp_health_check():
    assert _provider_test_catalog_key("custom-smtp") == "smtp"


@pytest.mark.parametrize(
    ("credentials", "expected"),
    [
        (
            {"key_id": "rzp_test_key", "api_key": "razorpay-secret"},
            {"api_key": "rzp_test_key", "api_secret": "razorpay-secret"},
        ),
        (
            {"api_key": "rzp_test_key", "api_secret": "razorpay-secret"},
            {"api_key": "rzp_test_key", "api_secret": "razorpay-secret"},
        ),
    ],
)
def test_razorpay_dashboard_and_manual_credentials_normalize(credentials, expected):
    assert _normalize_razorpay_credentials(credentials) == expected


def test_razorpay_health_check_uses_basic_auth_and_read_only_get(monkeypatch):
    captured = {}

    def safe_request(method, url, headers=None, payload=None, timeout=10.0, **kwargs):
        captured.update(method=method, url=url, headers=headers, payload=payload)
        return 200, {}, '{"count":0,"items":[]}'

    monkeypatch.setattr("app.security.outbound_url.request_public_https_url", safe_request)
    result = IntegrationService(None)._test_credentials(
        "razorpay",
        {"api_key": "rzp_test_key", "api_secret": "razorpay-secret"},
    )

    expected_auth = base64.b64encode(b"rzp_test_key:razorpay-secret").decode()
    assert result["success"] is True
    assert captured["method"] == "GET"
    assert captured["url"] == "https://api.razorpay.com/v1/payments?count=1"
    assert captured["headers"]["Authorization"] == f"Basic {expected_auth}"
    assert captured["payload"] is None


def test_smtp_health_check_calls_safe_tls_login_without_sending_mail(monkeypatch):
    captured = {}

    def safe_login(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(outbound_url, "verify_public_smtp_login", safe_login)
    result = IntegrationService(None)._test_credentials(
        "smtp",
        {
            "smtp_host": "smtp.example.com",
            "smtp_port": "587",
            "username": "mailbox@example.com",
            "password": "app-password",
            "from_email": "mailbox@example.com",
            "use_tls": "true",
        },
    )

    assert result["success"] is True
    assert "no email was sent" in result["message"].lower()
    assert captured == {
        "host": "smtp.example.com",
        "port": 587,
        "username": "mailbox@example.com",
        "password": "app-password",
        "use_tls": True,
        "timeout": 10.0,
    }


def test_smtp_transport_pins_public_ip_and_uses_tls_without_sending_mail(monkeypatch):
    captured = {"events": []}
    monkeypatch.setattr(
        outbound_url.socket,
        "getaddrinfo",
        lambda host, port, **kwargs: [
            (outbound_url.socket.AF_INET, outbound_url.socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))
        ],
    )
    monkeypatch.setattr(
        outbound_url.socket,
        "create_connection",
        lambda address, timeout: captured.update(socket_address=address) or object(),
    )

    class FakeSMTP:
        def __init__(self, host, port, timeout=None, **kwargs):
            self._socket = self._get_socket(host, port, timeout)
            captured.update(host=host, port=port, timeout=timeout)

        def _get_socket(self, host, port, timeout):
            raise AssertionError("pinned SMTP transport should override _get_socket")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def ehlo(self):
            captured["events"].append("ehlo")

        def starttls(self, context=None):
            captured["events"].append("starttls")
            return 220, b"ready"

        def login(self, username, password):
            captured["events"].append(("login", username, password))

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    outbound_url.verify_public_smtp_login(
        "smtp.example.com", 587, "mailbox@example.com", "app-password", use_tls=True
    )

    assert captured["socket_address"] == ("93.184.216.34", 587)
    assert captured["host"] == "smtp.example.com"
    assert captured["port"] == 587
    assert captured["events"].count("starttls") == 1
    assert ("login", "mailbox@example.com", "app-password") in captured["events"]
    assert "sendmail" not in captured["events"]


def test_smtp_rejects_private_dns_destinations_before_connecting(monkeypatch):
    monkeypatch.setattr(
        outbound_url.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (outbound_url.socket.AF_INET, outbound_url.socket.SOCK_STREAM, 6, "", ("127.0.0.1", 587))
        ],
    )
    with pytest.raises(ValueError, match="public IP"):
        outbound_url._resolve_public_smtp_destination("mail.internal.example", 587)


def test_smtp_requires_tls():
    with pytest.raises(ValueError, match="TLS is required"):
        outbound_url.verify_public_smtp_login(
            "smtp.example.com", 587, "mailbox@example.com", "secret", use_tls=False
        )


@pytest.mark.asyncio
async def test_custom_superglue_provider_verification_captures_http_status(monkeypatch):
    from app.core import superglue_client

    captured = {}

    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}

        def json(self):
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url, headers=None, json=None):
            if url.endswith("/v1/tools"):
                captured["tool"] = json
                return FakeResponse(201)
            if url.endswith("/run"):
                captured["run"] = json
                return FakeResponse(200, {
                    "status": "success",
                    "stepResults": [{
                        "stepId": "verify_provider",
                        "success": True,
                        "http": {"statusCode": 200},
                    }],
                })
            raise AssertionError("Unexpected Superglue POST URL")

        async def delete(self, *_args, **_kwargs):
            return FakeResponse(204)

    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        superglue_client, "_get_config",
        lambda: ("https://superglue.example", "test-token"),
    )
    monkeypatch.setattr(
        superglue_client, "_system_headers",
        lambda: {"Authorization": "Bearer test-token"},
    )
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", FakeAsyncClient)

    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-provider",
        tenant_id="tenant-1",
        test_url="https://provider.example/health",
        auth_type="bearer",
        credentials={"api_key": "synthetic-token"},
    )

    assert result["success"] is True
    assert captured["tool"]["steps"][0]["config"]["captureHttpResponse"] is True
    assert "sourceData.verify_provider" in captured["tool"]["outputTransform"]
    assert captured["run"]["includeStepResultData"] is True
    assert "includeStepResultData" not in captured["run"]["options"]
    assert captured["run"]["options"]["async"] is False


@pytest.mark.asyncio
async def test_custom_superglue_provider_verification_fetches_full_results_after_async_poll(monkeypatch):
    from app.core import superglue_client

    captured = {"get_urls": []}

    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}

        def json(self):
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url, headers=None, json=None):
            if url.endswith("/v1/tools"):
                return FakeResponse(201)
            if url.endswith("/run"):
                captured["run"] = json
                return FakeResponse(202, {"status": "running", "runId": "run-123"})
            raise AssertionError("Unexpected Superglue POST URL")

        async def get(self, url, headers=None):
            captured["get_urls"].append(url)
            if url.endswith("/v1/runs/run-123"):
                return FakeResponse(200, {
                    "status": "success",
                    "runId": "run-123",
                    "resultStorageUri": "internal://stored-result",
                    "stepResults": [{"stepId": "verify_provider", "success": True}],
                })
            if url.endswith("/v1/runs/run-123/results"):
                return FakeResponse(200, {
                    "stepResults": [{
                        "stepId": "verify_provider",
                        "success": True,
                        "http": {"statusCode": 204, "headers": {}},
                    }],
                })
            raise AssertionError("Unexpected Superglue GET URL")

        async def delete(self, *_args, **_kwargs):
            return FakeResponse(204)

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        superglue_client, "_get_config",
        lambda: ("https://superglue.example", "test-token"),
    )
    monkeypatch.setattr(
        superglue_client, "_system_headers",
        lambda: {"Authorization": "Bearer test-token"},
    )
    import asyncio

    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(asyncio, "sleep", no_sleep)

    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-provider",
        tenant_id="tenant-1",
        test_url="https://provider.example/health",
        auth_type="bearer",
        credentials={"api_key": "synthetic-token"},
    )

    assert result["success"] is True
    assert result["status_code"] == 204
    assert captured["run"]["includeStepResultData"] is True
    assert captured["run"]["options"]["async"] is False
    assert any(url.endswith("/v1/runs/run-123/results") for url in captured["get_urls"])


@pytest.mark.asyncio
async def test_custom_superglue_provider_verification_reads_http_status_from_output_transform(monkeypatch):
    from app.core import superglue_client

    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}

        def json(self):
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url, headers=None, json=None):
            if url.endswith("/v1/tools"):
                return FakeResponse(201)
            if url.endswith("/run"):
                return FakeResponse(200, {
                    "status": "success",
                    "stepResults": [{"stepId": "verify_provider", "success": True}],
                    "data": {"statusCode": 200, "stepSuccess": True},
                })
            raise AssertionError("Unexpected Superglue POST URL")

        async def delete(self, *_args, **_kwargs):
            return FakeResponse(204)

    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        superglue_client, "_get_config",
        lambda: ("https://superglue.example", "test-token"),
    )
    monkeypatch.setattr(
        superglue_client, "_system_headers",
        lambda: {"Authorization": "Bearer test-token"},
    )
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", FakeAsyncClient)

    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-provider",
        tenant_id="tenant-1",
        test_url="https://provider.example/health",
        auth_type="bearer",
        credentials={"api_key": "synthetic-token"},
    )

    assert result["success"] is True
    assert result["status_code"] == 200


@pytest.mark.asyncio
async def test_custom_superglue_provider_verification_accepts_explicit_step_success_without_result_storage_uri(monkeypatch):
    from app.core import superglue_client

    captured = {"get_urls": []}

    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}

        def json(self):
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url, headers=None, json=None):
            if url.endswith("/v1/tools"):
                return FakeResponse(201)
            if url.endswith("/run"):
                return FakeResponse(200, {
                    "status": "success",
                    "runId": "run-no-uri",
                    "stepResults": [{"stepId": "verify_provider", "success": True}],
                })
            raise AssertionError("Unexpected Superglue POST URL")

        async def get(self, url, headers=None):
            captured["get_urls"].append(url)
            return FakeResponse(404)

        async def delete(self, *_args, **_kwargs):
            return FakeResponse(204)

    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        superglue_client, "_get_config",
        lambda: ("https://superglue.example", "test-token"),
    )
    monkeypatch.setattr(
        superglue_client, "_system_headers",
        lambda: {"Authorization": "Bearer test-token"},
    )
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", FakeAsyncClient)

    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-provider",
        tenant_id="tenant-1",
        test_url="https://provider.example/health",
        auth_type="bearer",
        credentials={"api_key": "synthetic-token"},
    )

    assert result["success"] is True
    assert result["status_code"] is None
    assert result["evidence_source"] == "superglue-step-success"
    assert result["result_storage_available"] is False
    assert captured["get_urls"] == [
        "https://superglue.example/v1/runs/run-no-uri/results"
    ]
    assert "verified through Superglue" in result["message"]


@pytest.mark.asyncio
async def test_custom_superglue_provider_verification_accepts_step_success_without_numeric_http_status(monkeypatch):
    from app.core import superglue_client

    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}

        def json(self):
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url, headers=None, json=None):
            if url.endswith("/v1/tools"):
                return FakeResponse(201)
            if url.endswith("/run"):
                return FakeResponse(200, {
                    "status": "success",
                    "stepResults": [{"stepId": "verify_provider", "success": True}],
                    "data": {"stepSuccess": True},
                })
            raise AssertionError("Unexpected Superglue POST URL")

        async def delete(self, *_args, **_kwargs):
            return FakeResponse(204)

    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        superglue_client, "_get_config",
        lambda: ("https://superglue.example", "test-token"),
    )
    monkeypatch.setattr(
        superglue_client, "_system_headers",
        lambda: {"Authorization": "Bearer test-token"},
    )
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", FakeAsyncClient)

    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-provider",
        tenant_id="tenant-1",
        test_url="https://provider.example/health",
        auth_type="bearer",
        credentials={"api_key": "synthetic-token"},
    )

    assert result["success"] is True
    assert result["status_code"] is None
    assert result["evidence_source"] == "superglue-step-success"
    assert result["message"] == "Provider authentication verified through Superglue"


@pytest.mark.asyncio
async def test_custom_superglue_provider_verification_rejects_explicit_non_2xx_status(monkeypatch):
    from app.core import superglue_client

    class FakeResponse:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}

        def json(self):
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url, headers=None, json=None):
            if url.endswith("/v1/tools"):
                return FakeResponse(201)
            if url.endswith("/run"):
                return FakeResponse(200, {
                    "status": "success",
                    "stepResults": [{"stepId": "verify_provider", "success": True}],
                    "data": {"statusCode": 401, "stepSuccess": True},
                })
            raise AssertionError("Unexpected Superglue POST URL")

        async def delete(self, *_args, **_kwargs):
            return FakeResponse(204)

    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        superglue_client, "_get_config",
        lambda: ("https://superglue.example", "test-token"),
    )
    monkeypatch.setattr(
        superglue_client, "_system_headers",
        lambda: {"Authorization": "Bearer test-token"},
    )
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", FakeAsyncClient)

    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-provider",
        tenant_id="tenant-1",
        test_url="https://provider.example/health",
        auth_type="bearer",
        credentials={"api_key": "synthetic-token"},
    )

    assert result["success"] is False
    assert result["status_code"] == 401
