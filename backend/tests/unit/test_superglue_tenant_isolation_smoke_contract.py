"""Pure contract tests for the live Superglue tenant-isolation probe."""

import importlib.util
from pathlib import Path

import pytest


SCRIPT_PATH = Path(__file__).resolve().parents[3] / "scripts" / "superglue_tenant_isolation_smoke.py"
SPEC = importlib.util.spec_from_file_location("superglue_tenant_isolation_smoke", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)



LEGACY_SCRIPT_PATH = Path(__file__).resolve().parents[3] / "scripts" / "superglue_integration_smoke.py"
LEGACY_SPEC = importlib.util.spec_from_file_location("superglue_integration_smoke", LEGACY_SCRIPT_PATH)
assert LEGACY_SPEC is not None and LEGACY_SPEC.loader is not None
legacy_smoke = importlib.util.module_from_spec(LEGACY_SPEC)
LEGACY_SPEC.loader.exec_module(legacy_smoke)


@pytest.mark.parametrize("module", [smoke, legacy_smoke])
def test_request_json_sends_content_type_only_when_body_is_present(monkeypatch, module):
    seen = []

    class _Response:
        status = 204

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def read(self):
            return b""

    def fake_urlopen(request, timeout):
        seen.append(request)
        return _Response()

    monkeypatch.setattr(module, "urlopen", fake_urlopen)

    module.request_json(
        "https://sg.test/sgapi", "synthetic-admin-key", "parwa-test",
        "DELETE", "/v1/resources/temp", allowed=(204,),
    )
    assert seen[-1].get_header("Content-type") is None

    module.request_json(
        "https://sg.test/sgapi", "synthetic-admin-key", "parwa-test",
        "POST", "/v1/resources", body={"name": "synthetic"}, allowed=(204,),
    )
    assert seen[-1].get_header("Content-type") == "application/json"


def test_superglue_connection_payload_extracts_connection_id():
    payload = {
        "success": True,
        "data": {
            "id": "connection-123",
            "systemId": "parwa-readiness",
            "credentialKeys": [{"key": "api_key", "hasValue": True}],
        },
    }

    result = smoke._connection_details(payload)

    assert result["id"] == "connection-123"
    assert result["systemId"] == "parwa-readiness"


def test_superglue_connection_list_accepts_documented_collection_envelope():
    payload = {
        "success": True,
        "data": {
            "connections": [
                {"id": "connection-a", "systemId": "example"},
                {"id": "connection-b", "systemId": "example"},
            ],
        },
    }

    assert [row["id"] for row in smoke._list_items(payload, "connections")] == [
        "connection-a",
        "connection-b",
    ]


def test_superglue_connection_status_requires_connection_id():
    with pytest.raises(RuntimeError, match="connection ID"):
        smoke._connection_details({"data": {"credentialKeys": []}})


def test_tool_cleanup_falls_back_to_archiving_and_verifies_active_catalog(monkeypatch):
    calls = []

    def fake_request(base, token, session, method, path, body=None, allowed=(200,), **kwargs):
        calls.append((method, path, body))
        if method == "DELETE":
            raise RuntimeError("DELETE failed: unexpected HTTP 400")
        if method == "PUT":
            assert body == {"archived": True}
            return 200, {"success": True}
        if method == "GET":
            return 200, {"data": []}
        raise AssertionError(f"Unexpected request: {method} {path}")

    monkeypatch.setattr(smoke, "request_json", fake_request)
    result = smoke._delete_or_archive_tool(
        "https://sg.test/sgapi", "admin-key", "parwa-test",
        "/v1/tools/temporary", "temporary",
    )

    assert result == "archived"
    assert [call[0] for call in calls] == ["DELETE", "PUT", "GET"]


def test_tool_cleanup_rejects_archive_when_tool_is_still_active(monkeypatch):
    def fake_request(base, token, session, method, path, body=None, allowed=(200,), **kwargs):
        if method == "DELETE":
            raise RuntimeError("DELETE failed: unexpected HTTP 400")
        if method == "PUT":
            return 200, {"success": True}
        if method == "GET":
            return 200, {"data": [{"id": "temporary"}]}
        raise AssertionError(f"Unexpected request: {method} {path}")

    monkeypatch.setattr(smoke, "request_json", fake_request)
    with pytest.raises(RuntimeError, match="still lists the tool as active"):
        smoke._delete_or_archive_tool(
            "https://sg.test/sgapi", "admin-key", "parwa-test",
            "/v1/tools/temporary", "temporary",
        )


def test_safe_error_detail_redacts_secrets_and_ignores_unstructured_text():
    detail = smoke._safe_error_detail(
        '{"detail":"api_key: abc123 is invalid; password=secret456"}'
    )
    assert "abc123" not in detail
    assert "secret456" not in detail
    assert "[REDACTED]" in detail
    assert smoke._safe_error_detail("raw provider error with no JSON") == ""


def test_cleanup_removes_partial_service_account_when_api_key_was_not_returned(monkeypatch):
    calls = []

    def fake_request(base, token, session, method, path, body=None, allowed=(200,), **kwargs):
        calls.append((method, path, token))
        return 200, {}

    monkeypatch.setattr(smoke, "request_json", fake_request)
    failures = smoke._cleanup(
        "https://sg.test/sgapi",
        "admin-key",
        "parwa-test",
        {
            "accounts": [{"id": "partial-service-account"}],
            "system_id": "temporary-system",
            "tool_id": "temporary-tool",
        },
    )

    assert failures == []
    assert ("DELETE", "/v1/service-accounts/partial-service-account", "admin-key") in calls
    assert any(call[1] == "/v1/tools/temporary-tool" for call in calls)
    assert any(call[1].startswith("/v1/systems/temporary-system") for call in calls)
