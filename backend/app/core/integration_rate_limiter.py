"""Tenant-aware rate limiting for outbound integration calls.

The shared PARWA rate-limit bridge owns the actual sliding-window counter.
This adapter adds the API shape used by ExternalToolBus and the integration
health endpoint. The bridge is process-local; production-wide enforcement
across multiple workers still requires a shared Redis-backed counter.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Deque

from app.core.parwa_core_bridge import get_parwa_rate_limiter


INTEGRATION_RATE_LIMIT = 60
INTEGRATION_RATE_WINDOW_SECONDS = 60


class IntegrationRateLimiter:
    """Rate-limit provider calls by tenant and provider name."""

    def __init__(self, bridge=None) -> None:
        self._bridge = bridge or get_parwa_rate_limiter()
        self._lock = threading.Lock()
        self._usage: dict[tuple[str, str], Deque[float]] = defaultdict(deque)

    @staticmethod
    def _validate_key(integration_name: str, company_id: str) -> tuple[str, str]:
        name = str(integration_name or "").strip()
        tenant = str(company_id or "").strip()
        if not name or not tenant:
            raise ValueError("integration_name and company_id are required")
        return tenant, name

    def check_rate_limit(self, integration_name: str, company_id: str) -> bool:
        """Consume one call from the tenant/provider sliding window."""
        tenant, name = self._validate_key(integration_name, company_id)
        result = self._bridge.check_rate_limit(
            "integration",
            f"{tenant}:{name}",
        )
        return bool(getattr(result, "allowed", False))

    def record_call(self, integration_name: str, company_id: str) -> None:
        """Record usage for the integration health view.

        The bridge's check_rate_limit already consumes the quota. This
        separate counter is only for the health endpoint's usage display.
        """
        tenant, name = self._validate_key(integration_name, company_id)
        now = time.monotonic()
        key = (tenant, name)
        with self._lock:
            calls = self._usage[key]
            cutoff = now - INTEGRATION_RATE_WINDOW_SECONDS
            while calls and calls[0] <= cutoff:
                calls.popleft()
            calls.append(now)

    def clear_integration(self, integration_name: str, company_id: str) -> None:
        """Clear this tenant's local usage and shared rate-limit window."""
        tenant, name = self._validate_key(integration_name, company_id)
        try:
            self._bridge.reset("integration", f"{tenant}:{name}")
        finally:
            with self._lock:
                self._usage.pop((tenant, name), None)

    def get_all_status(self, company_id: str) -> dict[str, dict[str, int | bool]]:
        """Return recent usage for only the requested tenant."""
        tenant = str(company_id or "").strip()
        if not tenant:
            return {}

        now = time.monotonic()
        cutoff = now - INTEGRATION_RATE_WINDOW_SECONDS
        status: dict[str, dict[str, int | bool]] = {}
        with self._lock:
            for (entry_tenant, integration_name), calls in list(self._usage.items()):
                while calls and calls[0] <= cutoff:
                    calls.popleft()
                if entry_tenant != tenant:
                    continue
                used = len(calls)
                status[integration_name] = {
                    "used": used,
                    "limit": INTEGRATION_RATE_LIMIT,
                    "remaining": max(0, INTEGRATION_RATE_LIMIT - used),
                    "is_limited": used >= INTEGRATION_RATE_LIMIT,
                }
        return status


_rate_limiter: IntegrationRateLimiter | None = None
_rate_limiter_lock = threading.Lock()


def get_integration_rate_limiter() -> IntegrationRateLimiter:
    """Return the process-wide integration rate limiter."""
    global _rate_limiter
    if _rate_limiter is None:
        with _rate_limiter_lock:
            if _rate_limiter is None:
                _rate_limiter = IntegrationRateLimiter()
    return _rate_limiter
