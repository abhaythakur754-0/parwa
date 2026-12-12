"""Regression tests for safe integration disconnect cleanup adapters."""
from __future__ import annotations

from app.core import integration_rate_limiter as rate_limiter_module
from app.core import parwa_core_bridge
from app.core.integration_disconnect_handler import IntegrationDisconnectHandler
from app.core.integration_rate_limiter import IntegrationRateLimiter


class FakeRateLimitBridge:
    def __init__(self) -> None:
        self.reset_calls: list[tuple[str, str]] = []

    def reset(self, category: str, identifier: str) -> None:
        self.reset_calls.append((category, identifier))


def test_clear_integration_resets_shared_and_local_rate_limit_state():
    bridge = FakeRateLimitBridge()
    limiter = IntegrationRateLimiter(bridge=bridge)
    limiter.record_call("hubspot", "tenant-a")

    assert limiter.get_all_status("tenant-a")["hubspot"]["used"] == 1
    limiter.clear_integration("hubspot", "tenant-a")

    assert limiter.get_all_status("tenant-a") == {}
    assert bridge.reset_calls == [("integration", "tenant-a:hubspot")]


def test_circuit_breaker_bridge_python_fallback_can_open_and_close(monkeypatch):
    monkeypatch.setattr(parwa_core_bridge, "_RUST_AVAILABLE", False)
    manager = parwa_core_bridge._CircuitBreakerBridge()

    assert manager.get_all_states() == {}
    manager.register("tenant-a:hubspot")
    assert "tenant-a:hubspot" in manager.get_all_states()

    assert manager.force_open("tenant-a:hubspot") is True
    assert manager.get_state("tenant-a:hubspot") == "open"

    assert manager.force_close("tenant-a:hubspot") is True
    assert manager.get_state("tenant-a:hubspot") == "closed"


def test_disconnect_handler_uses_public_rate_limit_and_circuit_breaker_apis(monkeypatch):
    fake_rate_bridge = FakeRateLimitBridge()
    limiter = IntegrationRateLimiter(bridge=fake_rate_bridge)
    limiter.record_call("hubspot", "tenant-a")

    monkeypatch.setattr(rate_limiter_module, "get_integration_rate_limiter", lambda: limiter)
    monkeypatch.setattr(parwa_core_bridge, "_RUST_AVAILABLE", False)
    manager = parwa_core_bridge._CircuitBreakerBridge()
    monkeypatch.setattr(parwa_core_bridge, "get_parwa_circuit_breaker", lambda: manager)

    handler = IntegrationDisconnectHandler()
    handler._clear_rate_limits("tenant-a", "hubspot")
    handler._open_circuit_breaker("tenant-a:hubspot")

    assert limiter.get_all_status("tenant-a") == {}
    assert fake_rate_bridge.reset_calls == [("integration", "tenant-a:hubspot")]
    assert manager.get_state("tenant-a:hubspot") == "open"

    handler._close_circuit_breaker("tenant-a:hubspot")
    assert manager.get_state("tenant-a:hubspot") == "closed"
