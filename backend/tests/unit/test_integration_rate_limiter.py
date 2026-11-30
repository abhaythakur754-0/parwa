"""Tests for tenant-aware outbound integration rate limiting."""

from types import SimpleNamespace

import pytest

from app.core.integration_rate_limiter import IntegrationRateLimiter


class _Bridge:
    def __init__(self, allowed=True):
        self.allowed = allowed
        self.calls = []

    def check_rate_limit(self, category, identifier):
        self.calls.append((category, identifier))
        return SimpleNamespace(allowed=self.allowed)


def test_rate_limit_uses_integration_and_tenant_provider_key():
    bridge = _Bridge(allowed=False)
    limiter = IntegrationRateLimiter(bridge=bridge)

    assert limiter.check_rate_limit("stripe", "tenant-a") is False
    assert bridge.calls == [("integration", "tenant-a:stripe")]


def test_rate_limit_requires_tenant_scope():
    limiter = IntegrationRateLimiter(bridge=_Bridge())

    with pytest.raises(ValueError, match="company_id"):
        limiter.check_rate_limit("stripe", "")


def test_usage_status_is_scoped_to_requested_tenant():
    limiter = IntegrationRateLimiter(bridge=_Bridge())

    limiter.record_call("stripe", "tenant-a")
    limiter.record_call("stripe", "tenant-b")
    limiter.record_call("brevo", "tenant-a")

    status = limiter.get_all_status("tenant-a")

    assert set(status) == {"stripe", "brevo"}
    assert status["stripe"]["used"] == 1
    assert status["brevo"]["used"] == 1
    assert limiter.get_all_status("tenant-b") == {"stripe": {
        "used": 1,
        "limit": 60,
        "remaining": 59,
        "is_limited": False,
    }}
    assert limiter.get_all_status("") == {}
