"""Durable Superglue queue rows must follow async run outcomes."""

from unittest.mock import AsyncMock

import pytest

from app.core import superglue_client


class _QueueDB:
    bind = None

    def add(self, row):
        self.row = row

    def commit(self):
        pass

    def close(self):
        pass


class _Response:
    status_code = 200

    @staticmethod
    def json():
        return {"status": "RUNNING", "runId": "run-async-1"}


class _HTTPClient:
    def __init__(self, **_kwargs):
        self.post = AsyncMock(return_value=_Response())

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


@pytest.fixture
def execute_tool_dependencies(monkeypatch):
    from database import base

    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "12345678901234567890123456789012")
    monkeypatch.setattr(base, "SessionLocal", _QueueDB)
    monkeypatch.setattr(superglue_client, "_get_config", lambda: ("https://sg.test", "admin-token"))
    monkeypatch.setattr(superglue_client, "_get_tenant_api_key", lambda _tenant: "tenant-token")
    monkeypatch.setattr(superglue_client, "_get_core_url", lambda: "https://sg.test/sgapi/v1/tools")
    monkeypatch.setattr(superglue_client, "_session_headers", lambda: {})
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", _HTTPClient)


class _SyncSuccessResponse:
    status_code = 200

    @staticmethod
    def json():
        return {
            "status": "SUCCESS",
            "runId": "run-sync-1",
            "data": {"updated": True},
            "stepResults": [{"stepId": "update_contact", "success": True}],
        }


class _SyncSuccessClient(_HTTPClient):
    def __init__(self, **_kwargs):
        self.post = AsyncMock(return_value=_SyncSuccessResponse())


@pytest.mark.asyncio
async def test_sync_oss_success_status_completes_durable_queue_record(
    monkeypatch, execute_tool_dependencies,
):
    deleted = []
    failed = []
    monkeypatch.setattr(
        superglue_client,
        "httpx",
        superglue_client.httpx,
    )
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", _SyncSuccessClient)
    monkeypatch.setattr(
        superglue_client,
        "_delete_superglue_call_row",
        lambda call_id, tenant: deleted.append((call_id, tenant)),
    )
    monkeypatch.setattr(superglue_client, "_mark_superglue_call_failed", lambda *args: failed.append(args))

    result = await superglue_client.execute_tool(
        "read-contact", {}, tenant_id="tenant-a", safety_level="read",
    )

    assert result["success"] is True
    assert result["data"] == {"updated": True}
    assert result["run_id"] == "run-sync-1"
    assert len(deleted) == 1
    assert deleted[0][1] == "tenant-a"
    assert failed == []


@pytest.mark.asyncio
async def test_async_success_completes_durable_queue_record(monkeypatch, execute_tool_dependencies):
    deleted = []
    failed = []
    monkeypatch.setattr(
        superglue_client,
        "_delete_superglue_call_row",
        lambda call_id, tenant: deleted.append((call_id, tenant)),
    )
    monkeypatch.setattr(superglue_client, "_mark_superglue_call_failed", lambda *args: failed.append(args))
    monkeypatch.setattr(
        superglue_client,
        "_poll_run_status",
        AsyncMock(return_value={"success": True, "run_id": "run-async-1"}),
    )

    result = await superglue_client.execute_tool(
        "update-contact", {"name": "A"}, tenant_id="tenant-a",
        idempotency_key="tenant-a:ticket-1:update-contact", safety_level="write",
    )

    assert result["success"] is True
    assert len(deleted) == 1
    assert deleted[0][1] == "tenant-a"
    assert failed == []


@pytest.mark.asyncio
async def test_async_terminal_failure_marks_queue_failed(monkeypatch, execute_tool_dependencies):
    deleted = []
    failed = []
    monkeypatch.setattr(superglue_client, "_delete_superglue_call_row", lambda *args: deleted.append(args))
    monkeypatch.setattr(superglue_client, "_mark_superglue_call_failed", lambda *args: failed.append(args))
    monkeypatch.setattr(
        superglue_client,
        "_poll_run_status",
        AsyncMock(return_value={"success": False, "error": "provider rejected operation"}),
    )

    result = await superglue_client.execute_tool(
        "update-contact", {"name": "A"}, tenant_id="tenant-a",
        idempotency_key="tenant-a:ticket-2:update-contact", safety_level="write",
    )

    assert result["success"] is False
    assert len(failed) == 1
    assert deleted == []


@pytest.mark.asyncio
async def test_async_timeout_keeps_queue_for_safe_recovery_or_manual_reconciliation(
    monkeypatch, execute_tool_dependencies,
):
    deleted = []
    failed = []
    monkeypatch.setattr(superglue_client, "_delete_superglue_call_row", lambda *args: deleted.append(args))
    monkeypatch.setattr(superglue_client, "_mark_superglue_call_failed", lambda *args: failed.append(args))
    monkeypatch.setattr(
        superglue_client,
        "_poll_run_status",
        AsyncMock(return_value={
            "success": False,
            "error": "run did not complete",
            "outcome_ambiguous": True,
        }),
    )

    result = await superglue_client.execute_tool(
        "update-contact", {"name": "A"}, tenant_id="tenant-a",
        idempotency_key="tenant-a:ticket-3:update-contact", safety_level="write",
    )

    assert result["success"] is False
    assert result["outcome_ambiguous"] is True
    assert deleted == []
    assert failed == []


@pytest.mark.asyncio
async def test_superglue_http_5xx_is_recorded_as_ambiguous(monkeypatch, execute_tool_dependencies):
    class ServerErrorResponse:
        status_code = 503

        @staticmethod
        def json():
            return {"error": "upstream unavailable"}

    class ServerErrorClient(_HTTPClient):
        def __init__(self, **_kwargs):
            self.post = AsyncMock(return_value=ServerErrorResponse())

    from app.core import superglue_client as client_module
    monkeypatch.setattr(client_module.httpx, "AsyncClient", ServerErrorClient)
    terminal = []
    monkeypatch.setattr(
        client_module,
        "_mark_superglue_call_failed",
        lambda *args, **kwargs: terminal.append((args, kwargs)),
    )

    result = await client_module.execute_tool(
        "update-contact", {"name": "A"}, tenant_id="tenant-a",
        idempotency_key="tenant-a:ticket-4:update-contact", safety_level="write",
    )

    assert result["success"] is False
    assert result["outcome_ambiguous"] is True
    assert terminal[0][1]["status"] == "ambiguous"
