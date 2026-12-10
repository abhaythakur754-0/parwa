"""Regression tests for worker-thread tenant-context propagation."""

import asyncio

from app.core.tenant_context import get_tenant_context, tenant_context
from app.services.pipeline_dispatcher import _run_async_safely


def test_async_work_thread_receives_the_current_tenant_context() -> None:
    async def read_tenant_context() -> str | None:
        return get_tenant_context()

    async def invoke_from_running_loop() -> str | None:
        with tenant_context("tenant-thread-propagation"):
            return _run_async_safely(read_tenant_context())

    assert asyncio.run(invoke_from_running_loop()) == "tenant-thread-propagation"
    assert get_tenant_context() is None
