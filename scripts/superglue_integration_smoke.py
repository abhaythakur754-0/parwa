#!/usr/bin/env python3
"""Live Superglue integration contract probe using only synthetic test data."""
from __future__ import annotations
import base64
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def _safe_error_detail(raw):
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    detail = payload.get("detail") or payload.get("message") or payload.get("error")
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("error") or detail.get("code")
    if not isinstance(detail, str):
        return ""
    import re
    detail = re.sub(
        r"(?i)(authorization|api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*[^,\s}]+",
        r"\1=[REDACTED]", detail,
    )
    return detail[:180]


def request_json(base, token, session, method, path, body=None, allowed=(200,), include_error_detail=False):
    data = None if body is None else json.dumps(body).encode()
    headers = {
        "Authorization": f"Bearer {token}",
        "x-session-id": session,
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(base.rstrip("/") + path, data=data, method=method, headers=headers)
    try:
        with urlopen(req, timeout=45) as response:
            status, raw = response.status, response.read().decode()
    except HTTPError as exc:
        status, raw = exc.code, exc.read().decode("utf-8", errors="replace")[:300]
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"{method} {path}: {type(exc).__name__}") from exc
    if status not in allowed:
        detail = _safe_error_detail(raw) if include_error_detail else ""
        suffix = f": {detail}" if detail else ""
        raise RuntimeError(f"{method} {path}: unexpected HTTP {status}{suffix}")
    if status in (204, 404) or not raw:
        return status, {}
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{method} {path}: response was not JSON") from exc


def _wait_for_terminal_run(base, token, session, initial):
    """Poll asynchronous Superglue executions to a terminal status."""
    run = initial
    status = str(run.get("status", "")).lower()
    run_id = run.get("runId") or run.get("run_id")
    if status in {"running", "queued", "pending"} and not run_id:
        raise RuntimeError("Superglue returned a running probe without a run ID")
    for _ in range(30):
        if status not in {"running", "queued", "pending"}:
            break
        time.sleep(2)
        _, run = request_json(
            base, token, session, "GET",
            "/v1/runs/" + quote(str(run_id), safe=""),
            allowed=(200,),
        )
        status = str(run.get("status", "")).lower()
    return run


def _run_inline_probe(base, token, session, system_id, url, headers):
    """Run one disposable, read-only request tool through Superglue."""
    tool = {
        "id": f"{system_id}-inline-{uuid.uuid4().hex[:8]}",
        "name": "PARWA inline credential probe",
        "instruction": "Perform one read-only GET request and return its response.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
        "steps": [{
            "id": "credential_probe",
            "instruction": "Send the configured request without modifying remote data.",
            "config": {
                "type": "request",
                "systemId": system_id,
                "method": "GET",
                "url": url,
                "headers": headers,
                "captureHttpResponse": True,
            },
        }],
    }
    _, initial = request_json(
        base,
        token,
        session,
        "POST",
        "/v1/tools/run",
        {
            "tool": tool,
            "payload": {},
            "options": {"timeout": 30, "includeStepResultData": True},
        },
        (200, 202),
        include_error_detail=True,
    )
    run = _wait_for_terminal_run(base, token, session, initial)
    run_status = str(run.get("status", "")).lower()
    step_results = run.get("stepResults")
    if not isinstance(step_results, list):
        step_results = []
    step = next(
        (item for item in step_results if isinstance(item, dict) and item.get("stepId") == "credential_probe"),
        {},
    )
    http_metadata = step.get("http") if isinstance(step.get("http"), dict) else {}
    status_code = http_metadata.get("statusCode")
    if run_status not in {"success", "completed"}:
        raise RuntimeError(
            "Inline Superglue probe finished unsuccessfully "
            f"(status={run_status or 'unknown'}, http_status={status_code or 'unavailable'}, "
            f"step_success={step.get('success')})"
        )
    if step.get("success") is not True:
        raise RuntimeError(
            f"Inline Superglue probe step failed (http_status={status_code or 'unavailable'})"
        )
    if status_code != 200:
        raise RuntimeError(
            f"Inline Superglue probe did not expose HTTP 200 (http_status={status_code or 'unavailable'})"
        )
    data = step.get("data")
    if not isinstance(data, dict):
        data = run.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("Inline Superglue credential probe returned no response data")
    return data


def _delete_or_archive_tool(base, token, session, tool_path, tool_id):
    try:
        request_json(base, token, session, "DELETE", tool_path, allowed=(200, 204, 404), include_error_detail=True)
        return "deleted"
    except RuntimeError as delete_error:
        if "HTTP 400" not in str(delete_error):
            raise
        # Some Superglue OSS gateways reject DELETE for saved tools even though
        # PUT supports archiving. Use the supported archive operation as a safe
        # fallback, then verify it disappears from the active tool catalogue.
        request_json(
            base, token, session, "PUT", tool_path, {"archived": True}, allowed=(200,), include_error_detail=True
        )
        _, listed = request_json(base, token, session, "GET", "/v1/tools", allowed=(200,))
        rows = listed.get("data", listed) if isinstance(listed, dict) else listed
        if isinstance(rows, dict):
            rows = rows.get("items", rows.get("tools", []))
        if isinstance(rows, list) and any(
            isinstance(item, dict) and item.get("id") == tool_id for item in rows
        ):
            raise RuntimeError("Superglue accepted archive update but still lists the tool as active")
        return "archived"


def main():
    base = os.environ.get("SUPERGLUE_API_URL", "").strip().rstrip("/")
    token = os.environ.get("SUPERGLUE_AUTH_TOKEN", "").strip()
    session = os.environ.get("SUPERGLUE_SESSION_ID", "parwa-integration-readiness").strip()
    tenant = os.environ.get("PARWA_SUPERGLUE_SMOKE_TENANT_ID", "integration-readiness").strip()
    if not base or not token:
        raise RuntimeError("SUPERGLUE_API_URL and SUPERGLUE_AUTH_TOKEN are required")

    suffix = uuid.uuid4().hex[:10]
    system_id = f"tenant_{tenant}__parwa-readiness-{suffix}"
    tool_id = f"tenant_{tenant}__parwa-readiness-{suffix}"
    system_path = "/v1/systems/" + quote(system_id, safe="")
    tool_path = "/v1/tools/" + quote(tool_id, safe="")
    probe_secret = "parwa-synthetic-probe-" + uuid.uuid4().hex
    header_secret = "parwa-header-probe-" + uuid.uuid4().hex
    query_secret = "parwa-query-probe-" + uuid.uuid4().hex
    basic_username = "parwa-readiness"
    basic_password = "parwa-basic-probe-" + uuid.uuid4().hex[:12]
    basic_auth = "Basic " + base64.b64encode(
        f"{basic_username}:{basic_password}".encode()
    ).decode("ascii")
    result = {
        "builder_agent_used": False, "customer_data_used": False,
        "system_create": "not_run", "system_read": "not_run", "system_list": "not_run",
        "tool_create": "not_run", "tool_list": "not_run", "tool_run": "not_run",
        "credential_reference_resolution": "not_run",
        "custom_header_credential_resolution": "not_run",
        "query_parameter_credential_resolution": "not_run",
        "basic_auth_credential_resolution": "not_run",
        "tool_cleanup": "not_run",
        "tool_cleanup_method": "not_run", "system_cleanup": "not_run",
    }
    failure = None
    try:
        system = {
            "id": system_id, "name": "PARWA disposable readiness probe",
            "url": "https://httpbin.org", "credentials": {
                "api_key": probe_secret,
                "header_secret": header_secret,
                "query_secret": query_secret,
                "basic_auth": basic_auth,
            },
            "specificInstructions": "Disposable readiness probe; read-only GET only.",
            "icon": "", "metadata": {"parwa_tenant_id": tenant, "parwa_readiness_probe": True},
            "environment": "prod", "multiTenancyMode": "disabled", "templateName": "",
        }
        request_json(base, token, session, "POST", "/v1/systems", system, (200, 201))
        result["system_create"] = "passed"
        request_json(base, token, session, "GET", system_path + "?env=prod", allowed=(200,))
        result["system_read"] = "passed"

        _, listed = request_json(base, token, session, "GET", "/v1/systems?limit=1000&mode=prod", allowed=(200,))
        rows = listed.get("data", listed) if isinstance(listed, dict) else listed
        if isinstance(rows, dict):
            rows = rows.get("items", [])
        if not isinstance(rows, list) or not any(isinstance(x, dict) and x.get("id") == system_id for x in rows):
            raise RuntimeError("System listing did not return the disposable namespaced system")
        result["system_list"] = "passed"

        tool = {
            "id": tool_id, "name": "PARWA disposable connection probe",
            "instruction": "Read the public HTTP echo response. Do not modify remote state.",
            "inputSchema": {"type": "object", "properties": {}, "required": []},
            "steps": [{
                "id": "echo_headers", "instruction": "Read HTTP echo headers.",
                "config": {
                    "type": "request", "systemId": system_id, "method": "GET",
                    "url": "https://httpbin.org/headers",
                    "headers": {"Authorization": f"Bearer <<{system_id}_api_key>>"},
                },
            }],
        }
        request_json(base, token, session, "POST", "/v1/tools", tool, (200, 201))
        result["tool_create"] = "passed"

        _, listed = request_json(base, token, session, "GET", "/v1/tools", allowed=(200,))
        rows = listed.get("data", listed) if isinstance(listed, dict) else listed
        if isinstance(rows, dict):
            rows = rows.get("items", rows.get("tools", []))
        if not isinstance(rows, list) or not any(isinstance(x, dict) and x.get("id") == tool_id for x in rows):
            raise RuntimeError("Tool listing did not return the saved namespaced tool")
        result["tool_list"] = "passed"

        _, run = request_json(base, token, session, "POST", tool_path + "/run", {"inputs": {}}, (200, 202))
        if str(run.get("status", "")).lower() not in {"success", "completed"}:
            raise RuntimeError(f"Tool execution did not complete successfully (status={run.get('status', 'unknown')})")
        result["tool_run"] = "passed"
        result["credential_reference_resolution"] = (
            "passed" if probe_secret in json.dumps(run, separators=(",", ":")) else "failed"
        )
        if result["credential_reference_resolution"] != "passed":
            raise RuntimeError("Superglue did not resolve the synthetic system credential at runtime")

        header_data = _run_inline_probe(
            base, token, session, system_id, "https://httpbin.org/headers",
            {"X-Parwa-Probe": f"<<{system_id}_header_secret>>"},
        )
        echoed_headers = header_data.get("headers") or {}
        result["custom_header_credential_resolution"] = (
            "passed"
            if any(
                str(key).lower() == "x-parwa-probe" and value == header_secret
                for key, value in echoed_headers.items()
            )
            else "failed"
        )
        if result["custom_header_credential_resolution"] != "passed":
            raise RuntimeError("Superglue did not resolve a custom-header credential reference")

        query_data = _run_inline_probe(
            base, token, session, system_id,
            f"https://httpbin.org/get?parwa_probe=<<{system_id}_query_secret>>",
            {},
        )
        result["query_parameter_credential_resolution"] = (
            "passed"
            if (query_data.get("args") or {}).get("parwa_probe") == query_secret
            else "failed"
        )
        if result["query_parameter_credential_resolution"] != "passed":
            raise RuntimeError("Superglue did not resolve a query-parameter credential reference")

        basic_data = _run_inline_probe(
            base, token, session, system_id,
            f"https://httpbin.org/basic-auth/{basic_username}/{basic_password}",
            {"Authorization": f"<<{system_id}_basic_auth>>"},
        )
        result["basic_auth_credential_resolution"] = (
            "passed"
            if basic_data.get("authenticated") is True and basic_data.get("user") == basic_username
            else "failed"
        )
        if result["basic_auth_credential_resolution"] != "passed":
            raise RuntimeError("Superglue did not resolve the synthetic Basic-auth credential reference")
    except Exception as exc:
        failure = str(exc)
    finally:
        try:
            result["tool_cleanup_method"] = _delete_or_archive_tool(
                base, token, session, tool_path, tool_id,
            )
            result["tool_cleanup"] = "passed"
        except Exception as exc:
            result["tool_cleanup"] = "failed"
            failure = failure or f"Tool cleanup failed: {exc}"
        try:
            request_json(base, token, session, "DELETE", system_path + "?env=prod", allowed=(200, 204, 404), include_error_detail=True)
            result["system_cleanup"] = "passed"
        except Exception as exc:
            result["system_cleanup"] = "failed"
            failure = failure or f"System cleanup failed: {exc}"

    result["success"] = failure is None
    if failure:
        result["error"] = failure
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    output = Path(__file__).resolve().parent / "out" / "superglue_integration_smoke.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"success": False, "error": str(exc), "builder_agent_used": False, "customer_data_used": False}))
        raise SystemExit(1)
