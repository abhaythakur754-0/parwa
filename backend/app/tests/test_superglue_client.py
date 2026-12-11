"""
Unit tests for app/core/superglue_client.py

Covers:
- is_configured()
- namespaced_tool_id()
- _get_config()
- list_tools() (mocked HTTP)
- execute_tool() (mocked HTTP)
- verify_tool_exists() (mocked HTTP)
- BC-008: never crashes on network errors
- Tenant isolation (namespacing)

Run: pytest backend/app/tests/test_superglue_client.py -v
"""

import sys
import os

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from app.core.superglue_client import (
    is_configured,
    namespaced_tool_id,
    _get_config,
    _get_llm_key,
    DEFAULT_SUPERGLUE_URL,
)


class _QueueQuery:
    def filter(self, *args, **kwargs):
        return self

    def delete(self):
        return 0

    def first(self):
        return None


class _QueueDB:
    bind = None

    def add(self, row):
        self.row = row

    def query(self, model):
        return _QueueQuery()

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


# ── Config ──


@pytest.fixture(autouse=True)
def fake_superglue_credentials(monkeypatch):
    """Mock HTTP tests use synthetic credentials, never production secrets."""
    monkeypatch.setenv("SUPERGLUE_API_URL", "https://superglue.test/sgapi")
    monkeypatch.setenv("SUPERGLUE_AUTH_TOKEN", "test-superglue-token")
    monkeypatch.setenv("SUPERGLUE_LLM_API_KEY", "test-superglue-llm-key")
    monkeypatch.setenv("SUPERGLUE_ARCHIVE_INGEST_TOKEN", "test-archive-ingest-token")
    monkeypatch.setenv("SUPERGLUE_ARCHIVE_READ_TOKEN", "test-archive-read-token")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "12345678901234567890123456789012")
    from app.core import superglue_client
    from database import base
    monkeypatch.setattr(superglue_client, "_get_tenant_api_key", lambda tenant_id: "test-tenant-key")
    monkeypatch.setattr(base, "SessionLocal", lambda: _QueueDB())


class TestGetConfig:
    def test_fails_closed_when_no_env(self):
        with patch.dict(os.environ, {}, clear=True):
            url, token = _get_config()
            assert url == DEFAULT_SUPERGLUE_URL
            assert token == ""
            assert _get_llm_key() == ""


class TestIsConfigured:
    def test_missing_environment_credentials_disable_superglue(self):
        with patch.dict(os.environ, {}, clear=True):
            assert is_configured() is False

    def test_configured_empty_url(self):
        with patch.dict(os.environ, {"SUPERGLUE_API_URL": "", "SUPERGLUE_AUTH_TOKEN": "tok"}):
            assert is_configured() is False

    def test_configured_empty_token(self):
        with patch.dict(os.environ, {"SUPERGLUE_API_URL": "https://x.com", "SUPERGLUE_AUTH_TOKEN": ""}):
            assert is_configured() is False


# ── Tenant Isolation ──


class TestNamespacedToolId:
    def test_basic_namespacing(self):
        result = namespaced_tool_id("refund-tool", "tenant-abc")
        assert result == "tenant_tenant-abc__refund-tool"

    def test_already_namespaced_passthrough(self):
        tool_id = "tenant_tenant-abc__refund-tool"
        result = namespaced_tool_id(tool_id, "tenant-abc")
        assert result == tool_id

    def test_no_tenant_returns_raw(self):
        result = namespaced_tool_id("refund-tool", "")
        assert result == "refund-tool"

    def test_none_tenant_returns_raw(self):
        result = namespaced_tool_id("refund-tool", None)
        assert result == "refund-tool"

    def test_different_tenants_different_ids(self):
        id1 = namespaced_tool_id("refund-tool", "tenant-1")
        id2 = namespaced_tool_id("refund-tool", "tenant-2")
        assert id1 != id2

    def test_uuid_tenant(self):
        result = namespaced_tool_id("get-order", "abc-123-def-456")
        assert result == "tenant_abc-123-def-456__get-order"


# ── List Tools (mocked HTTP) ──


class TestListTools:
    @pytest.mark.asyncio
    async def test_returns_tools_on_200(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"data": [
            {"id": "tenant_tenant-test__refund-tool", "name": "Refund"},
            {"id": "tenant_other__secret-tool", "name": "Other tenant"},
        ]}

        with patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            from app.core.superglue_client import list_tools
            tools = await list_tools(tenant_id="tenant-test")
            assert len(tools) == 1
            assert tools[0]["id"] == "tenant_tenant-test__refund-tool"

    @pytest.mark.asyncio
    async def test_returns_empty_on_non_200(self):
        mock_response = MagicMock()
        mock_response.status_code = 500

        with patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            from app.core.superglue_client import list_tools
            tools = await list_tools(tenant_id="tenant-test")
            assert tools == []

    @pytest.mark.asyncio
    async def test_returns_empty_on_network_error(self):
        with patch("app.core.superglue_client.httpx.AsyncClient", side_effect=Exception("network down")):
            from app.core.superglue_client import list_tools
            tools = await list_tools(tenant_id="tenant-test")
            assert tools == []


# ── Execute Tool (mocked HTTP) ──


class TestExecuteTool:
    @pytest.mark.asyncio
    async def test_queue_persistence_failure_blocks_http_execution(self, monkeypatch):
        from database import base
        from app.core.superglue_client import execute_tool

        monkeypatch.setattr(base, "SessionLocal", lambda: (_ for _ in ()).throw(RuntimeError("queue unavailable")))
        with patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls:
            result = await execute_tool(
                "refund-tool",
                {"amount": 1000},
                tenant_id="tenant-test",
                idempotency_key="tenant-test:ticket-1:refund-tool",
            )
            assert result["success"] is False
            assert "Durable tenant call queue" in result["error"]
            mock_client_cls.assert_not_called()

    @pytest.mark.asyncio
    async def test_requires_tenant_context(self):
        from app.core.superglue_client import execute_tool

        result = await execute_tool("refund-tool", {"email": "a@b.com"})
        assert result["success"] is False
        assert "Tenant context" in result["error"]

    @pytest.mark.asyncio
    async def test_success_response(self):
        # execute_tool checks res.json()["status"] == "success" to determine success
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"status": "success", "data": {"result": "refund_processed"}}

        with patch(
            "app.core.superglue_client.verify_tool_exists",
            new=AsyncMock(return_value=True),
        ), patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            from app.core.superglue_client import execute_tool
            result = await execute_tool(
                "refund-tool",
                {"email": "a@b.com"},
                tenant_id="tenant-test",
                idempotency_key="tenant-test:ticket-2:refund-tool",
            )
            assert result["success"] is True

    @pytest.mark.asyncio
    async def test_applies_tenant_namespace(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"data": {}, "success": True}

        with patch(
            "app.core.superglue_client.verify_tool_exists",
            new=AsyncMock(return_value=True),
        ), patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.post = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            from app.core.superglue_client import execute_tool
            await execute_tool(
                "refund-tool",
                {},
                tenant_id="t-123",
                idempotency_key="t-123:ticket-3:refund-tool",
            )
            # Verify the URL contains the namespaced tool_id
            call_args = mock_client.post.call_args
            assert "tenant_t-123__refund-tool" in call_args[0][0]

    @pytest.mark.asyncio
    async def test_network_error_returns_failure(self):
        with patch("app.core.superglue_client.httpx.AsyncClient", side_effect=Exception("timeout")):
            from app.core.superglue_client import execute_tool
            result = await execute_tool("refund-tool", {"email": "a@b.com"})
            assert result["success"] is False
            assert "error" in result


    @pytest.mark.asyncio
    async def test_write_timeout_is_recorded_as_ambiguous(self):
        from app.core import superglue_client

        with patch(
            "app.core.superglue_client.verify_tool_exists",
            new=AsyncMock(return_value=True),
        ), patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls, patch(
            "app.core.superglue_client._mark_superglue_call_failed"
        ) as mark_failed:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.post = AsyncMock(side_effect=TimeoutError("connection dropped"))
            mock_client_cls.return_value = mock_client

            result = await superglue_client.execute_tool(
                "refund-tool",
                {"amount": 100},
                tenant_id="tenant-test",
                idempotency_key="tenant-test:ticket-timeout:refund-tool",
                safety_level="financial",
            )

        assert result["success"] is False
        assert result["outcome_ambiguous"] is True
        assert "outcome is unknown" in result["error"].lower()
        mark_failed.assert_called_once()
        assert mark_failed.call_args.kwargs["status"] == "ambiguous"

    @pytest.mark.asyncio
    async def test_read_timeout_remains_non_ambiguous(self):
        from app.core import superglue_client

        with patch(
            "app.core.superglue_client.verify_tool_exists",
            new=AsyncMock(return_value=True),
        ), patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls, patch(
            "app.core.superglue_client._mark_superglue_call_failed"
        ) as mark_failed:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.post = AsyncMock(side_effect=TimeoutError("read timeout"))
            mock_client_cls.return_value = mock_client

            result = await superglue_client.execute_tool(
                "get-order",
                {"order_id": "order-1"},
                tenant_id="tenant-test",
                idempotency_key="tenant-test:ticket-read:get-order",
                safety_level="read",
            )

        assert result["success"] is False
        assert result["outcome_ambiguous"] is False
        mark_failed.assert_called_once()
        assert mark_failed.call_args.kwargs["status"] == "failed"


# ── Verify Tool Exists ──


class TestVerifyToolExists:
    @pytest.mark.asyncio
    async def test_returns_true_on_200(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"id": "tenant_tenant-test__refund-tool", "archived": False}

        with patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            from app.core.superglue_client import verify_tool_exists
            assert await verify_tool_exists("refund-tool", tenant_id="tenant-test") is True

    @pytest.mark.asyncio
    async def test_returns_false_on_archived(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"id": "tenant_tenant-test__refund-tool", "archived": True}

        with patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            from app.core.superglue_client import verify_tool_exists
            assert await verify_tool_exists("refund-tool", tenant_id="tenant-test") is False

    @pytest.mark.asyncio
    async def test_returns_false_on_404(self):
        mock_response = MagicMock()
        mock_response.status_code = 404

        with patch("app.core.superglue_client.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_response)
            mock_client_cls.return_value = mock_client

            from app.core.superglue_client import verify_tool_exists
            assert await verify_tool_exists("refund-tool", tenant_id="tenant-test") is False

    @pytest.mark.asyncio
    async def test_returns_false_on_network_error(self):
        """Fail closed: an unreachable Superglue server cannot verify a tool."""
        with patch("app.core.superglue_client.httpx.AsyncClient", side_effect=Exception("network")):
            from app.core.superglue_client import verify_tool_exists
            assert await verify_tool_exists("refund-tool", tenant_id="tenant-test") is False

# ── Archive-backed provider verification ──


def _archive_record(run_id, tool_id, status_class="2xx", source="step-success-implies-2xx", status_code=None):
    evidence = {"httpStatusClass": status_class, "source": source}
    if status_code is not None:
        evidence["httpStatusCode"] = status_code
    return {
        "runId": run_id,
        "success": True,
        "data": {
            "run": {"id": run_id, "status": "success", "toolId": tool_id},
            "stepResults": [{"stepId": "verify_provider", "success": True}],
            "evidence": evidence,
        },
        "error": None,
    }


class TestSuperglueArchiveEvidence:
    def test_accepts_inferred_2xx_only_with_matching_run_and_tool(self):
        from app.core.superglue_client import _parse_superglue_archive_record
        result = _parse_superglue_archive_record(
            _archive_record("run-1", "temporary-tool"), "run-1", "temporary-tool"
        )
        assert result == {
            "valid": True, "status_code": None, "http_status_class": "2xx",
            "evidence_source": "step-success-implies-2xx",
        }

    def test_preserves_and_rejects_explicit_provider_404(self):
        from app.core.superglue_client import _parse_superglue_archive_record
        record = _archive_record("run-1", "temporary-tool", "4xx", "step-http-response", 404)
        record["success"] = False
        result = _parse_superglue_archive_record(record, "run-1", "temporary-tool")
        assert result["valid"] is False
        assert result["status_code"] == 404

    @pytest.mark.parametrize("record,run_id,tool_id", [
        (_archive_record("other-run", "tool"), "run-1", "tool"),
        (_archive_record("run-1", "other-tool"), "run-1", "tool"),
        ({"runId": "run-1", "success": True, "data": {}}, "run-1", "tool"),
        (_archive_record("run-1", "tool", source="untrusted-inference"), "run-1", "tool"),
    ])
    def test_rejects_mismatched_or_incomplete_archive_evidence(self, record, run_id, tool_id):
        from app.core.superglue_client import _parse_superglue_archive_record
        assert _parse_superglue_archive_record(record, run_id, tool_id)["valid"] is False

    @pytest.mark.asyncio
    async def test_verification_sends_webhook_and_reads_archive_with_separate_bearer(self):
        from app.core.superglue_client import verify_custom_provider_via_superglue
        create_response = MagicMock(status_code=201)
        run_response = MagicMock(status_code=200)
        run_response.json.return_value = {"status": "success", "runId": "archive-run-1"}
        delete_response = MagicMock(status_code=204)
        with patch("app.core.superglue_client.httpx.AsyncClient") as factory:
            client = AsyncMock()
            client.__aenter__ = AsyncMock(return_value=client)
            client.__aexit__ = AsyncMock(return_value=False)
            client.post = AsyncMock(side_effect=[create_response, run_response])
            client.delete = AsyncMock(return_value=delete_response)
            async def archive_get(url, **kwargs):
                tool_id = client.post.call_args_list[0].kwargs["json"]["id"]
                response = MagicMock(status_code=200)
                response.json.return_value = _archive_record("archive-run-1", tool_id)
                return response
            client.get = AsyncMock(side_effect=archive_get)
            factory.return_value = client
            result = await verify_custom_provider_via_superglue(
                "custom-provider", "tenant-test", "https://provider.example.test/health",
                "bearer", {"api_key": "synthetic-provider-key"},
            )
        run_request = client.post.call_args_list[1].kwargs["json"]
        assert run_request["options"]["webhookUrl"].endswith(
            "/sgq/run-results/ingest?token=test-archive-ingest-token"
        )
        assert result["success"] is True
        assert result["status_code"] is None
        assert result["result_storage_available"] is True
        assert result["evidence_source"] == "step-success-implies-2xx"
        assert client.get.await_args.kwargs["headers"]["Authorization"] == "Bearer test-archive-read-token"
        assert "test-archive-read-token" not in str(result)

    @pytest.mark.asyncio
    async def test_missing_archive_credentials_fails_before_creating_remote_tool(self, monkeypatch):
        from app.core.superglue_client import verify_custom_provider_via_superglue
        monkeypatch.delenv("SUPERGLUE_ARCHIVE_INGEST_TOKEN")
        with patch("app.core.superglue_client.httpx.AsyncClient") as factory:
            result = await verify_custom_provider_via_superglue(
                "custom-provider", "tenant-test", "https://provider.example.test/health",
                "bearer", {"api_key": "synthetic-provider-key"},
            )
        assert result["success"] is False
        assert "archive is not configured" in result["error"]
        factory.assert_not_called()

    @pytest.mark.asyncio
    async def test_archive_unauthorized_fails_closed(self):
        from app.core.superglue_client import verify_custom_provider_via_superglue
        create_response = MagicMock(status_code=201)
        run_response = MagicMock(status_code=200)
        run_response.json.return_value = {"status": "success", "runId": "archive-run-unauthorized"}
        unauthorized = MagicMock(status_code=401)
        delete_response = MagicMock(status_code=204)
        with patch("app.core.superglue_client.httpx.AsyncClient") as factory:
            client = AsyncMock()
            client.__aenter__ = AsyncMock(return_value=client)
            client.__aexit__ = AsyncMock(return_value=False)
            client.post = AsyncMock(side_effect=[create_response, run_response])
            client.get = AsyncMock(return_value=unauthorized)
            client.delete = AsyncMock(return_value=delete_response)
            factory.return_value = client
            result = await verify_custom_provider_via_superglue(
                "custom-provider", "tenant-test", "https://provider.example.test/health",
                "bearer", {"api_key": "synthetic-provider-key"},
            )
        assert result["success"] is False
        assert result["result_storage_available"] is False
        assert "test-archive-read-token" not in str(result)

    @pytest.mark.asyncio
    async def test_cleanup_failure_overrides_valid_archive_evidence(self):
        from app.core.superglue_client import verify_custom_provider_via_superglue
        create_response = MagicMock(status_code=201)
        run_response = MagicMock(status_code=200)
        run_response.json.return_value = {"status": "success", "runId": "archive-run-cleanup"}
        delete_response = MagicMock(status_code=500)
        with patch("app.core.superglue_client.httpx.AsyncClient") as factory:
            client = AsyncMock()
            client.__aenter__ = AsyncMock(return_value=client)
            client.__aexit__ = AsyncMock(return_value=False)
            client.post = AsyncMock(side_effect=[create_response, run_response])
            client.delete = AsyncMock(return_value=delete_response)
            async def archive_get(url, **kwargs):
                tool_id = client.post.call_args_list[0].kwargs["json"]["id"]
                response = MagicMock(status_code=200)
                response.json.return_value = _archive_record("archive-run-cleanup", tool_id)
                return response
            client.get = AsyncMock(side_effect=archive_get)
            factory.return_value = client
            result = await verify_custom_provider_via_superglue(
                "custom-provider", "tenant-test", "https://provider.example.test/health",
                "bearer", {"api_key": "synthetic-provider-key"},
            )
        assert result["success"] is False
        assert "could not remove" in result["error"]
