"""Pure contract tests for the live Superglue OSS tenant-namespace probe."""

import importlib.util
from pathlib import Path

import pytest


SCRIPT_PATH = Path(__file__).resolve().parents[3] / "scripts" / "superglue_tenant_isolation_smoke.py"
SPEC = importlib.util.spec_from_file_location("superglue_tenant_isolation_smoke", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


def test_tenant_resource_ids_use_stable_disjoint_namespaces():
    tenant_a = smoke.namespaced_id("company-a", "support-api")
    tenant_b = smoke.namespaced_id("company-b", "support-api")

    assert tenant_a == "tenant_company-a__support-api"
    assert tenant_b == "tenant_company-b__support-api"
    assert tenant_a != tenant_b
    with pytest.raises(ValueError, match="required"):
        smoke.namespaced_id("", "support-api")


def test_superglue_list_parser_accepts_direct_and_wrapped_collections():
    direct = {"data": [{"id": "tenant_a__system"}]}
    wrapped = {"data": {"tools": [{"id": "tenant_a__tool"}]}}

    assert smoke._list_items(direct, "systems") == [{"id": "tenant_a__system"}]
    assert smoke._list_items(wrapped, "tools") == [{"id": "tenant_a__tool"}]


def test_tool_cleanup_falls_back_to_archiving_and_verifies_active_catalog(monkeypatch):
    calls = []

    def fake_request(base, token, session, method, path, body=None, allowed=(200,), **kwargs):
        calls.append((method, path, body))
        if method == "DELETE":
            raise smoke.ProbeError(method, path, 400, "synthetic failure")
        if method == "PUT":
            assert body == {"archived": True}
            return {"success": True}
        if method == "GET":
            return {"data": []}
        raise AssertionError(f"Unexpected request: {method} {path}")

    monkeypatch.setattr(smoke, "request_json", fake_request)
    result = smoke._delete_or_archive_tool(
        "https://sg.test/sgapi", "admin-key", "parwa-test", "tenant_a__tool",
    )

    assert result == "archived"
    assert [call[0] for call in calls] == ["DELETE", "PUT", "GET"]


def test_tool_cleanup_rejects_archive_when_tool_is_still_active(monkeypatch):
    def fake_request(base, token, session, method, path, body=None, allowed=(200,), **kwargs):
        if method == "DELETE":
            raise smoke.ProbeError(method, path, 400, "synthetic failure")
        if method == "PUT":
            return {"success": True}
        if method == "GET":
            return {"data": [{"id": "tenant_a__tool"}]}
        raise AssertionError(f"Unexpected request: {method} {path}")

    monkeypatch.setattr(smoke, "request_json", fake_request)
    with pytest.raises(RuntimeError, match="remains in Superglue"):
        smoke._delete_or_archive_tool(
            "https://sg.test/sgapi", "admin-key", "parwa-test", "tenant_a__tool",
        )


def test_safe_error_detail_redacts_secrets_and_ignores_unstructured_text():
    detail = smoke._safe_error_detail(
        '{"detail":"api_key: abc123 is invalid; password=secret456"}'
    )
    assert "abc123" not in detail
    assert "secret456" not in detail
    assert "[REDACTED]" in detail
    assert smoke._safe_error_detail("raw provider error with no JSON") == ""


@pytest.mark.parametrize("module", [smoke])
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


def test_tenant_probe_runs_each_namespaced_tool_with_distinct_credentials(monkeypatch):
    calls = []

    def fake_request(base, token, session, method, path, body=None, allowed=(200,), **kwargs):
        calls.append((method, path))
        if path.endswith("/tenant_tenant-a__probe/run"):
            return {"status": "success", "data": {"authorization": "secret-a"}}
        if path.endswith("/tenant_tenant-b__probe/run"):
            return {"status": "success", "data": {"authorization": "secret-b"}}
        raise AssertionError(f"Unexpected request: {method} {path}")

    monkeypatch.setattr(smoke, "request_json", fake_request)
    smoke._verify_tool_run(
        "https://sg.test/sgapi", "admin-key", "parwa-test",
        "tenant_tenant-a__probe", "secret-a", "secret-b",
    )
    smoke._verify_tool_run(
        "https://sg.test/sgapi", "admin-key", "parwa-test",
        "tenant_tenant-b__probe", "secret-b", "secret-a",
    )

    assert len(calls) == 2


def test_tenant_probe_rejects_cross_namespace_credential_resolution(monkeypatch):
    monkeypatch.setattr(
        smoke,
        "request_json",
        lambda *_args, **_kwargs: {
            "status": "success",
            "data": {
                "authorization": "tenant-a-secret",
                "leaked_other_tenant_credential": "tenant-b-secret",
            },
        },
    )

    with pytest.raises(RuntimeError, match="Tenant namespace mix-up"):
        smoke._verify_tool_run(
            "https://sg.test/sgapi", "admin-key", "parwa-test",
            "tenant_tenant-a__probe", "tenant-a-secret", "tenant-b-secret",
        )

def test_identity_summary_keeps_only_role_ids_and_reports_write_role():
    admin = smoke._safe_identity_summary({
        "userId": "do-not-store-user-id",
        "orgId": "do-not-store-org-id",
        "roles": [{"id": "admin", "name": "Admin"}],
    })
    assert admin == {
        "authenticated": True,
        "role_ids": ["admin"],
        "systems_write_role_present": True,
    }
    assert "orgId" not in admin and "userId" not in admin

    enduser = smoke._safe_identity_summary({"roleIds": ["enduser"]})
    assert enduser["systems_write_role_present"] is False

