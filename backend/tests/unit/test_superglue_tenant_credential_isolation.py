"""Superglue OSS systems API and PARWA tenant-isolation tests."""

from types import SimpleNamespace

import pytest

from app.core import superglue_client


def _archive_record(
    run_id, tool_id, *, status_code=200, status_class="2xx",
    source="step-http-response", success=True, run_status="success",
    step_success=True, include_evidence=True,
):
    evidence = {}
    if include_evidence:
        if status_code is not None:
            evidence["httpStatusCode"] = status_code
        if status_class is not None:
            evidence["httpStatusClass"] = status_class
        if source is not None:
            evidence["source"] = source
    return {
        "runId": run_id,
        "success": success,
        "data": {
            "run": {"id": run_id, "status": run_status, "toolId": tool_id},
            "stepResults": [{"stepId": "verify_provider", "success": step_success}],
            "evidence": evidence,
        },
        "error": None,
    }


class _Response:
    def __init__(self, status_code, body, text=""):
        self.status_code = status_code
        self._body = body
        self.text = text

    def json(self):
        return self._body


class _Client:
    def __init__(self, calls, *, get_responses=None, post_response=None, patch_response=None, delete_response=None):
        self.calls = calls
        self.get_responses = list(get_responses or [])
        self.post_response = post_response or _Response(201, {"data": {}})
        self.patch_response = patch_response or _Response(200, {"data": {}})
        self.delete_response = delete_response or _Response(204, {})

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        if "/sgq/run-results/" in url:
            run_id = url.rsplit("/", 1)[-1]
            tool_request = next(
                (call[2].get("json") for call in self.calls
                 if call[0] == "POST" and call[1].endswith("/v1/tools")),
                {},
            )
            return _Response(200, _archive_record(run_id, (tool_request or {}).get("id", "")))
        if self.get_responses:
            return self.get_responses.pop(0)
        return _Response(404, {})

    async def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return self.post_response

    async def patch(self, url, **kwargs):
        self.calls.append(("PATCH", url, kwargs))
        return self.patch_response

    async def put(self, url, **kwargs):
        self.calls.append(("PUT", url, kwargs))
        return _Response(200, {"id": url.rsplit("/", 1)[-1]})

    async def delete(self, url, **kwargs):
        self.calls.append(("DELETE", url, kwargs))
        return self.delete_response


def _configure(monkeypatch, calls, client):
    monkeypatch.setenv("SUPERGLUE_ARCHIVE_INGEST_TOKEN", "test-ingest-token")
    monkeypatch.setenv("SUPERGLUE_ARCHIVE_READ_TOKEN", "test-read-token")
    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(
        superglue_client,
        "_get_config",
        lambda: ("https://sg.test/sgapi", "admin-secret"),
    )
    monkeypatch.setattr(superglue_client, "_session_headers", lambda: {"x-session-id": "parwa-test"})
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", lambda **kwargs: client)


def test_superglue_requires_explicit_deployment_endpoint(monkeypatch):
    monkeypatch.delenv("SUPERGLUE_API_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_QUEUE_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_STATUS_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_CORE_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_LLM_URL", raising=False)
    monkeypatch.setenv("SUPERGLUE_AUTH_TOKEN", "runtime-token")
    monkeypatch.delenv("SUPERGLUE_LLM_API_KEY", raising=False)

    assert superglue_client._get_config() == ("", "runtime-token")
    assert superglue_client.is_configured() is False
    assert superglue_client._get_queue_url() == ""
    assert superglue_client._get_status_url() == ""
    assert superglue_client._get_core_url() == ""
    assert superglue_client._get_llm_url() == ""


def test_superglue_endpoints_derive_from_explicit_https_url_without_llm_key(monkeypatch):
    monkeypatch.setenv("SUPERGLUE_API_URL", "https://sg.example.test/sgapi/")
    monkeypatch.setenv("SUPERGLUE_AUTH_TOKEN", "runtime-token")
    monkeypatch.delenv("SUPERGLUE_QUEUE_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_STATUS_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_CORE_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_LLM_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_LLM_API_KEY", raising=False)

    assert superglue_client.is_configured() is True
    assert superglue_client._get_queue_url() == "https://sg.example.test/sgq/jobs"
    assert superglue_client._get_status_url() == "https://sg.example.test/sgq/jobs"
    assert superglue_client._get_core_url() == "https://sg.example.test/sgapi/v1/tools"
    assert superglue_client._get_llm_url() == "https://sg.example.test/sgai/v1/chat/completions"


def test_superglue_rejects_remote_http_endpoint_but_allows_local_development(monkeypatch):
    monkeypatch.setenv("SUPERGLUE_AUTH_TOKEN", "runtime-token")
    monkeypatch.setenv("SUPERGLUE_API_URL", "http://sg.example.test/sgapi")
    assert superglue_client.is_configured() is False

    monkeypatch.setenv("SUPERGLUE_API_URL", "http://127.0.0.1:9000/sgapi")
    assert superglue_client.is_configured() is True


def _system_record(system_id="tenant_tenant-1__hubspot"):
    return {
        "id": system_id,
        "name": "HubSpot",
        "url": "https://api.hubapi.com",
        "icon": "",
        "metadata": {"parwa_tenant_id": "tenant-1", "parwa_system_id": "hubspot", "api_key": "metadata-secret"},
        "credentials": {"api_key": "customer-secret", "access_token": "oauth-customer-secret"},
        "environment": "prod",
    }


@pytest.mark.asyncio
async def test_tool_listing_only_returns_authenticated_tenant_tools(monkeypatch):
    calls = []

    class ToolListClient(_Client):
        async def get(self, url, **kwargs):
            calls.append(("GET", url, kwargs))
            return _Response(200, {"success": True, "data": [
                {"id": "tenant_tenant-1__refund-tool", "name": "Refund"},
                {"id": "tenant_tenant-2__refund-tool", "name": "Other tenant refund"},
                {"id": "shared-admin-tool", "name": "Unscoped tool"},
            ]})

    _configure(monkeypatch, calls, ToolListClient(calls))
    tools = await superglue_client.list_tools("tenant-1")

    assert [tool["id"] for tool in tools] == ["tenant_tenant-1__refund-tool"]
    assert calls[0][1].endswith("/v1/tools")


@pytest.mark.asyncio
async def test_custom_provider_http_probe_runs_through_tenant_superglue_tool(monkeypatch):
    calls = []

    class ProbeClient(_Client):
        async def post(self, url, **kwargs):
            calls.append(("POST", url, kwargs))
            if url.endswith("/v1/tools"):
                return _Response(201, {"success": True, "data": {}})
            return _Response(200, {
                "status": "success",
                "runId": "run-probe",
                "data": {"ok": True},
                "stepResults": [{
                    "stepId": "verify_provider",
                    "success": True,
                    "http": {"statusCode": 200, "headers": {}},
                    "data": {"ok": True},
                }],
            })

    _configure(monkeypatch, calls, ProbeClient(calls))
    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-crm",
        tenant_id="tenant-1",
        test_url="https://api.example.test/v1/me",
        auth_type="api_key_header",
        credentials={"api_key": "do-not-send-plain", "header_name": "X-Customer-Key"},
    )

    assert result["success"] is True
    assert result["status_code"] == 200
    create_method, create_url, create_request = calls[0]
    run_method, run_url, run_request = calls[1]
    assert create_method == "POST"
    assert create_url.endswith("/v1/tools")
    assert run_method == "POST"
    assert run_url.endswith("/run")
    config = create_request["json"]["steps"][0]["config"]
    assert config["systemId"] == "tenant_tenant-1__custom-crm"
    assert config["headers"]["X-Customer-Key"] == "<<tenant_tenant-1__custom-crm_api_key>>"
    assert "do-not-send-plain" not in str(create_request["json"])
    assert run_request["json"]["inputs"] == {}


@pytest.mark.asyncio
async def test_custom_provider_query_auth_uses_tenant_credential_reference(monkeypatch):
    calls = []

    class ProbeClient(_Client):
        async def post(self, url, **kwargs):
            calls.append(("POST", url, kwargs))
            if url.endswith("/v1/tools"):
                return _Response(201, {"success": True, "data": {}})
            return _Response(200, {
                "status": "success",
                "runId": "run-query",
                "data": {"ok": True},
                "stepResults": [{
                    "stepId": "verify_provider",
                    "success": True,
                    "http": {"statusCode": 200, "headers": {}},
                }],
            })

    _configure(monkeypatch, calls, ProbeClient(calls))
    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-crm",
        tenant_id="tenant-1",
        test_url="https://api.example.test/v1/me?region=us&token=old",
        auth_type="api_key_query",
        credentials={"api_key": "do-not-send-plain", "param_name": "token"},
    )

    assert result["success"] is True
    config = calls[0][2]["json"]["steps"][0]["config"]
    assert config["url"].startswith("https://api.example.test/v1/me?")
    assert "region=us" in config["url"]
    assert "token=<<tenant_tenant-1__custom-crm_api_key>>" in config["url"]
    assert "old" not in config["url"]
    assert "do-not-send-plain" not in str(calls[0][2]["json"])


@pytest.mark.asyncio
async def test_custom_provider_probe_fails_when_superglue_run_fails(monkeypatch):
    calls = []

    class ProbeClient(_Client):
        async def post(self, url, **kwargs):
            calls.append(("POST", url, kwargs))
            return _Response(200, {
                "status": "failed",
                "stepResults": [{
                    "stepId": "verify_provider",
                    "success": False,
                    }],
            })

    _configure(monkeypatch, calls, ProbeClient(calls))
    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-crm",
        tenant_id="tenant-1",
        test_url="https://api.example.test/v1/me",
        auth_type="bearer",
        credentials={"api_key": "secret"},
    )

    assert result["success"] is False
    assert "did not succeed" in result["message"]


@pytest.mark.asyncio
async def test_basic_auth_credential_is_derived_inside_superglue_system(monkeypatch):
    import base64

    calls = []
    record = _system_record("tenant_tenant-1__custom-basic")
    client = _Client(
        calls,
        get_responses=[_Response(404, {})],
        post_response=_Response(201, {"success": True, "data": record}),
    )
    _configure(monkeypatch, calls, client)

    result = await superglue_client.create_system(
        system_id="custom-basic",
        name="Custom Basic",
        url="https://api.example.test",
        tenant_id="tenant-1",
        credentials={"username": "parwa-user", "password": "synthetic-password"},
        metadata={"auth_type": "basic_auth", "custom_provider": True},
    )

    assert result["success"] is True
    remote_credentials = calls[1][2]["json"]["credentials"]
    expected = "Basic " + base64.b64encode(b"parwa-user:synthetic-password").decode("ascii")
    assert remote_credentials["basic_auth"] == expected
    assert result["data"]["credentials"] == {}
    assert expected not in str(result)


@pytest.mark.asyncio
async def test_custom_provider_success_with_empty_response_body_still_verifies(monkeypatch):
    calls = []

    class ProbeClient(_Client):
        async def post(self, url, **kwargs):
            calls.append(("POST", url, kwargs))
            if url.endswith("/v1/tools"):
                return _Response(201, {"success": True})
            return _Response(200, {
                "status": "success",
                "runId": "run-empty",
                "stepResults": [{
                    "stepId": "verify_provider",
                    "success": True,
                    "http": {"statusCode": 204, "headers": {}},
                }],
            })

    _configure(monkeypatch, calls, ProbeClient(calls))
    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-empty",
        tenant_id="tenant-1",
        test_url="https://api.example.test/health",
        auth_type="bearer",
        credentials={"api_key": "secret"},
    )

    assert result["success"] is True


@pytest.mark.parametrize("http_metadata", [None, {"statusCode": 401}, {"statusCode": 500}])
@pytest.mark.asyncio
async def test_custom_provider_requires_real_2xx_http_status(monkeypatch, http_metadata):
    calls = []

    class ProbeClient(_Client):
        async def post(self, url, **kwargs):
            calls.append(("POST", url, kwargs))
            if url.endswith("/v1/tools"):
                return _Response(201, {"success": True})
            step = {"stepId": "verify_provider", "success": True}
            if http_metadata is not None:
                step["http"] = http_metadata
            return _Response(200, {"status": "success", "runId": "run-http-status", "stepResults": [step]})

        async def get(self, url, **kwargs):
            calls.append(("GET", url, kwargs))
            if "/sgq/run-results/" not in url:
                return _Response(404, {})
            tool_request = next(call[2].get("json") for call in calls if call[0] == "POST" and call[1].endswith("/v1/tools"))
            if http_metadata is None:
                record = _archive_record("run-http-status", tool_request["id"], include_evidence=False)
            else:
                code = http_metadata["statusCode"]
                record = _archive_record(
                    "run-http-status", tool_request["id"], status_code=code,
                    status_class=f"{code // 100}xx", success=False,
                    run_status="failed", step_success=False,
                )
            return _Response(200, record)

    _configure(monkeypatch, calls, ProbeClient(calls))
    result = await superglue_client.verify_custom_provider_via_superglue(
        system_id="custom-no-http-status",
        tenant_id="tenant-1",
        test_url="https://api.example.test/health",
        auth_type="bearer",
        credentials={"api_key": "secret"},
    )

    assert result["success"] is False
    assert result["status_code"] in (None, 401, 500)


def test_custom_provider_verification_route_uses_superglue_not_direct_http():
    from pathlib import Path

    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/superglue_systems.py").read_text(encoding="utf-8")
    assert "verify_custom_provider_via_superglue" in source
    assert "verify_custom_provider_credentials" not in source
    custom_branch = source.split('if custom_settings.get("custom_provider"):', 1)[1].split(
        "# ── Provider-specific credential test", 1
    )[0]
    assert "_set_mcp_connection_status" in custom_branch
    assert '"connected" if works else "error"' in custom_branch


@pytest.mark.asyncio
async def test_customer_credentials_create_tenant_namespaced_oss_system(monkeypatch):
    calls = []
    record = _system_record()
    client = _Client(
        calls,
        get_responses=[_Response(404, {})],
        post_response=_Response(201, {"success": True, "data": record}),
    )
    _configure(monkeypatch, calls, client)

    result = await superglue_client.create_system(
        system_id="hubspot",
        name="HubSpot",
        url="https://api.hubapi.com",
        tenant_id="tenant-1",
        credentials={"api_key": "customer-secret"},
        metadata={"auth_type": "api_key"},
        credential_url="https://api.hubapi.com",
    )

    assert result["success"] is True
    assert result["data"]["id"] == "hubspot"
    assert result["data"]["credentials"] == {}
    get_call, post_call = calls
    assert get_call[0] == "GET"
    assert get_call[1].endswith("/v1/systems/tenant_tenant-1__hubspot")
    assert get_call[2]["params"] == {"env": "prod"}
    assert post_call[0] == "POST"
    assert post_call[1].endswith("/v1/systems")
    assert post_call[2]["headers"]["Authorization"] == "Bearer admin-secret"
    assert post_call[2]["json"]["id"] == "tenant_tenant-1__hubspot"
    assert post_call[2]["json"]["environment"] == "prod"
    assert post_call[2]["json"]["credentials"] == {"api_key": "customer-secret"}
    assert post_call[2]["json"]["metadata"]["parwa_tenant_id"] == "tenant-1"


@pytest.mark.asyncio
async def test_reconnect_patches_existing_tenant_system(monkeypatch):
    calls = []
    record = _system_record()
    client = _Client(
        calls,
        get_responses=[_Response(200, {"success": True, "data": record})],
        patch_response=_Response(200, {"success": True, "data": record}),
    )
    _configure(monkeypatch, calls, client)

    result = await superglue_client.create_system(
        system_id="hubspot",
        name="HubSpot",
        url="https://api.hubapi.com",
        tenant_id="tenant-1",
        credentials={"api_key": "updated-secret"},
    )

    assert result["success"] is True
    assert [call[0] for call in calls] == ["GET", "PATCH"]
    assert calls[1][1].endswith("/v1/systems/tenant_tenant-1__hubspot?env=prod")
    assert calls[1][2]["json"]["credentials"] == {"api_key": "updated-secret"}


@pytest.mark.asyncio
async def test_get_system_never_returns_customer_credentials(monkeypatch):
    calls = []
    client = _Client(calls, get_responses=[_Response(200, {"success": True, "data": _system_record()})])
    _configure(monkeypatch, calls, client)

    result = await superglue_client.get_system("hubspot", tenant_id="tenant-1")

    assert result["success"] is True
    assert result["data"]["id"] == "hubspot"
    assert result["data"]["credentials"] == {}
    assert "customer-secret" not in str(result)
    assert "metadata-secret" not in str(result)
    assert "api_key" not in result["data"]["metadata"]
    assert calls[0][1].endswith("/v1/systems/tenant_tenant-1__hubspot")


@pytest.mark.asyncio
async def test_list_systems_only_returns_this_tenants_safe_records(monkeypatch):
    calls = []
    records = [
        _system_record(),
        {
            **_system_record("tenant_tenant-2__hubspot"),
            "metadata": {"parwa_tenant_id": "tenant-2"},
        },
    ]
    client = _Client(calls, get_responses=[_Response(200, {"success": True, "data": records})])
    _configure(monkeypatch, calls, client)

    result = await superglue_client.list_tenant_systems("tenant-1")

    assert len(result) == 1
    assert result[0]["id"] == "hubspot"
    assert result[0]["credentials"] == {}
    assert calls[0][1].endswith("/v1/systems")


@pytest.mark.asyncio
async def test_delete_only_targets_current_tenant_system(monkeypatch):
    calls = []
    client = _Client(calls, delete_response=_Response(204, {}))
    _configure(monkeypatch, calls, client)

    result = await superglue_client.delete_system("hubspot", tenant_id="tenant-1")

    assert result["success"] is True
    assert calls[0][0] == "DELETE"
    assert calls[0][1].endswith("/v1/systems/tenant_tenant-1__hubspot?env=prod")
    assert calls[0][2]["headers"]["Authorization"] == "Bearer admin-secret"
    assert "Content-Type" not in calls[0][2]["headers"]


@pytest.mark.asyncio
async def test_oss_oauth_exchange_and_status_fail_closed_without_managed_oauth(monkeypatch):
    calls = []
    client = _Client(calls)
    _configure(monkeypatch, calls, client)

    start = await superglue_client.start_oauth_exchange("hubspot", "tenant-1")
    status = await superglue_client.check_oauth_credentials("hubspot", "tenant-1")

    assert start["success"] is False
    assert start["unsupported"] is True
    assert "OSS API version" in start["error"]
    assert status["success"] is False
    assert status["connected"] is False
    assert status["unsupported"] is True
    assert "PARWA-owned OAuth callback" in status["error"]
    assert calls == []


def test_generated_tool_system_references_cannot_cross_tenant_namespaces():
    from app.core.superglue_tool_generator import _scope_tool_system_ids

    tool = {
        "steps": [{
            "id": "read_customer",
            "config": {"type": "request", "systemId": "hubspot"},
        }],
    }
    _scope_tool_system_ids(tool, "tenant-a")
    assert tool["steps"][0]["config"]["systemId"] == "tenant_tenant-a__hubspot"

    cross_tenant_tool = {
        "steps": [{
            "id": "read_customer",
            "config": {"type": "request", "systemId": "tenant_tenant-b__hubspot"},
        }],
    }
    with pytest.raises(ValueError, match="different tenant"):
        _scope_tool_system_ids(cross_tenant_tool, "tenant-a")


def test_tool_generator_maps_connected_systems_to_tenant_namespace():
    from app.core.superglue_tool_generator import (
        _format_integrations,
        _namespace_tenant_integrations,
    )

    source = {
        "hubspot": {"system_id": "hubspot", "status": "verified"},
        "database:postgres": {"system_id": "postgres", "status": "verified"},
    }
    scoped = _namespace_tenant_integrations(source, "tenant-123")
    assert scoped["hubspot"]["system_id"] == "tenant_tenant-123__hubspot"
    assert scoped["database:postgres"]["system_id"] == "tenant_tenant-123__postgres"
    systems = _format_integrations(source, tenant_id="tenant-123")
    assert {item["id"] for item in systems} == {
        "tenant_tenant-123__hubspot",
        "tenant_tenant-123__postgres",
    }
    assert all(item["credentials"] == {} for item in systems)


@pytest.mark.asyncio
async def test_legacy_tool_system_reference_migrates_only_when_tenant_system_exists(monkeypatch):
    calls = []
    tool_id = "tenant_tenant-1__legacy-refund"
    tool = {
        "id": tool_id,
        "archived": False,
        "steps": [{
            "id": "find_payment",
            "config": {"type": "request", "systemId": "stripe", "url": "https://api.stripe.com/v1/charges"},
        }],
    }
    client = _Client(calls, get_responses=[_Response(200, tool)])
    _configure(monkeypatch, calls, client)

    async def tenant_system_exists(system_id, tenant_id):
        assert system_id == "stripe"
        assert tenant_id == "tenant-1"
        return {"success": True, "record": {"id": "tenant_tenant-1__stripe"}}

    monkeypatch.setattr(superglue_client, "_fetch_system_record", tenant_system_exists)

    verified = await superglue_client.verify_tool_exists("legacy-refund", tenant_id="tenant-1")

    assert verified is True
    assert [call[0] for call in calls] == ["GET", "PUT"]
    assert calls[1][1].endswith("/v1/tools/" + tool_id)
    assert calls[1][2]["json"]["steps"][0]["config"]["systemId"] == "tenant_tenant-1__stripe"


@pytest.mark.asyncio
async def test_legacy_tool_reference_is_rejected_when_tenant_system_is_missing(monkeypatch):
    calls = []
    tool_id = "tenant_tenant-1__legacy-refund"
    tool = {
        "id": tool_id,
        "archived": False,
        "steps": [{
            "id": "find_payment",
            "config": {"type": "request", "systemId": "stripe"},
        }],
    }
    _configure(monkeypatch, calls, _Client(calls, get_responses=[_Response(200, tool)]))

    async def no_tenant_system(system_id, tenant_id):
        return {"success": False, "error": "System not found"}

    monkeypatch.setattr(superglue_client, "_fetch_system_record", no_tenant_system)

    verified = await superglue_client.verify_tool_exists("legacy-refund", tenant_id="tenant-1")

    assert verified is False
    assert [call[0] for call in calls] == ["GET"]


@pytest.mark.asyncio
async def test_async_run_poll_uses_backend_api_key_for_server_run_id(monkeypatch):
    calls = []

    class PollClient(_Client):
        async def get(self, url, **kwargs):
            calls.append(("GET", url, kwargs))
            return _Response(200, {
                "status": "success",
                "data": {"ok": True},
                "stepResults": [],
            })

    _configure(monkeypatch, calls, PollClient(calls))
    result = await superglue_client._poll_run_status(
        "run-created-by-this-request",
        tool_id="tenant_tenant-1__refund-tool",
        tenant_id="tenant-1",
    )

    assert result["success"] is True
    assert calls[0][1].endswith("/v1/runs/run-created-by-this-request")
    assert calls[0][2]["headers"]["Authorization"] == "Bearer admin-secret"


@pytest.mark.asyncio
async def test_tool_verification_uses_backend_key_and_namespaced_tool_id(monkeypatch):
    calls = []

    class _GetClient(_Client):
        async def get(self, url, **kwargs):
            calls.append((url, kwargs))
            return _Response(200, {"id": "tenant_tenant-123__refund-tool", "archived": False})

    client = _GetClient([])
    _configure(monkeypatch, calls, client)
    verified = await superglue_client.verify_tool_exists("refund-tool", tenant_id="tenant-123")

    assert verified is True
    url, request = calls[0]
    assert url.endswith("/v1/tools/tenant_tenant-123__refund-tool")
    assert request["headers"]["Authorization"] == "Bearer admin-secret"


@pytest.mark.asyncio
async def test_tool_regeneration_updates_existing_tenant_tool_after_duplicate_id(monkeypatch):
    from app.core import superglue_tool_generator

    calls = []
    client = _Client(
        calls,
        post_response=_Response(409, {"error": "Tool already exists"}),
    )
    monkeypatch.setattr(
        superglue_tool_generator,
        "_get_config",
        lambda: ("https://sg.test/sgapi", "admin-secret"),
    )
    monkeypatch.setattr(
        superglue_tool_generator,
        "_session_headers",
        lambda: {"x-session-id": "parwa-test"},
    )
    monkeypatch.setattr(
        superglue_tool_generator.httpx,
        "AsyncClient",
        lambda **kwargs: client,
    )
    tool = {
        "id": "tenant_tenant-1__refund-tool",
        "name": "Refund",
        "instruction": "Issue a customer refund",
        "steps": [{
            "id": "find_payment",
            "config": {"type": "request", "method": "GET", "url": "https://api.stripe.com/v1/charges"},
        }],
        "inputSchema": {"type": "object", "properties": {}},
    }

    result = await superglue_tool_generator._save_tool_to_superglue(tool)

    assert result["success"] is True
    assert result["tool_id"] == tool["id"]
    assert [call[0] for call in calls] == ["POST", "PUT"]
    assert calls[1][1].endswith("/v1/tools/tenant_tenant-1__refund-tool")
    assert calls[1][2]["json"]["archived"] is False
    assert calls[1][2]["json"]["steps"] == tool["steps"]


def test_recovery_reconciles_outer_idempotency_record_in_tenant_scope():
    from app.core.superglue_client import _sync_ticket_tool_execution_status

    class _DB:
        bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        def __init__(self):
            self.calls = []

        def execute(self, statement, params=None):
            self.calls.append((str(statement), params))

    db = _DB()
    _sync_ticket_tool_execution_status(
        db,
        company_id="tenant-a",
        idempotency_key="tenant-a:ticket-1:tool-1",
        status="completed",
    )

    assert len(db.calls) == 2
    assert "set_config('app.current_tenant_id'" in db.calls[0][0]
    sql, params = db.calls[1]
    assert "UPDATE ticket_tool_executions" in sql
    assert "company_id = :company_id" in sql
    assert params == {
        "status": "completed",
        "error_message": None,
        "idempotency_key": "tenant-a:ticket-1:tool-1",
        "company_id": "tenant-a",
    }


def test_recovery_only_replays_read_only_calls_automatically():
    from app.core.superglue_client import _can_safely_recover_tool_call

    assert _can_safely_recover_tool_call("read") is True
    assert _can_safely_recover_tool_call("sensitive_pii") is True
    for safety_level in ("write", "financial", "destructive", "unknown", None):
        assert _can_safely_recover_tool_call(safety_level) is False


def test_mcp_connection_stays_pending_until_provider_verification():
    from pathlib import Path

    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/superglue_systems.py").read_text(encoding="utf-8")
    assert 'status="pending_oauth" if auth_type == "oauth" else "pending"' in source
    assert '_set_mcp_connection_status(db, integration, system_id, "connected" if works else "error")' in source
