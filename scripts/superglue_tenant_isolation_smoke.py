#!/usr/bin/env python3
"""Live Superglue OSS tenant-namespace contract probe.

The current PARWA runtime exposes the OSS Systems/Tools API, not Enterprise
service-account connections. PARWA therefore isolates records using authenticated
company IDs and tenant-prefixed tool/system IDs. This probe creates two synthetic
tenant namespaces for the same logical provider, runs one tool per namespace, and
checks that each run resolves only that namespace's synthetic credential.

This is an end-to-end namespace-resolution probe, not a claim that OSS Superglue
enforces separate API-key principals for each PARWA tenant. PARWA's own tenant
authorization and PostgreSQL RLS remain the access-control boundary.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


class ProbeError(RuntimeError):
    def __init__(self, method: str, path: str, status: int, detail: str = ""):
        suffix = f": {detail}" if detail else ""
        super().__init__(f"{method} {path}: HTTP {status}{suffix}")
        self.status = status
        self.path = path
        self.detail = detail


def _safe_error_detail(raw: str) -> str:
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
    detail = re.sub(
        r"(?i)(authorization|api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*[^,\s}]+",
        r"\1=[REDACTED]",
        detail,
    )
    return detail[:180]


def request_json(
    base: str,
    token: str,
    session: str,
    method: str,
    path: str,
    body=None,
    allowed=(200,),
    include_error_detail: bool = False,
):
    payload = None if body is None else json.dumps(body).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {token}",
        "x-session-id": session,
    }
    if payload is not None:
        headers["Content-Type"] = "application/json"

    request = Request(
        base.rstrip("/") + path,
        data=payload,
        method=method,
        headers=headers,
    )
    try:
        with urlopen(request, timeout=45) as response:
            status = response.status
            raw = response.read().decode("utf-8")
    except HTTPError as exc:
        status = exc.code
        raw = exc.read().decode("utf-8", errors="replace")[:500]
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"{method} {path}: {type(exc).__name__}") from exc

    if status not in allowed:
        detail = _safe_error_detail(raw) if include_error_detail else ""
        raise ProbeError(method, path, status, detail)
    if status in (204, 404) or not raw:
        return {}
    try:
        result = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{method} {path}: response was not JSON") from exc
    return result if isinstance(result, dict) else {"data": result}


def _safe_identity_summary(payload: dict) -> dict:
    """Keep only role IDs from the authenticated identity response."""
    role_ids = payload.get("roleIds")
    if not isinstance(role_ids, list):
        roles = payload.get("roles")
        role_ids = [
            role.get("id")
            for role in roles
            if isinstance(role, dict) and isinstance(role.get("id"), str)
        ] if isinstance(roles, list) else []
    safe_role_ids = sorted({
        str(role_id).strip()[:80]
        for role_id in role_ids
        if isinstance(role_id, str) and role_id.strip()
    })
    write_role_present = any(
        role_id.lower() in {"admin", "member"} for role_id in safe_role_ids
    )
    return {
        "authenticated": True,
        "role_ids": safe_role_ids,
        "systems_write_role_present": write_role_present,
    }


def _list_items(payload: dict, collection: str) -> list[dict]:
    value = payload.get("data", payload)
    if isinstance(value, dict):
        value = value.get(collection) or value.get("items") or value.get("tools") or []
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def namespaced_id(tenant_id: str, resource_id: str) -> str:
    if not tenant_id or not resource_id:
        raise ValueError("Tenant and resource IDs are required")
    return f"tenant_{tenant_id}__{resource_id}"


def _system_body(system_id: str, label: str, synthetic_secret: str) -> dict:
    return {
        "id": system_id,
        "name": f"PARWA synthetic namespace probe {label}",
        "url": "https://httpbin.org",
        "credentials": {"api_key": synthetic_secret},
        "specificInstructions": "Synthetic readiness probe; read-only GET only.",
        "icon": "",
        "metadata": {"parwa_readiness_probe": True, "parwa_tenant_label": label},
        "environment": "prod",
        "multiTenancyMode": "disabled",
        "templateName": "",
    }


def _tool_body(tool_id: str, system_id: str, label: str) -> dict:
    return {
        "id": tool_id,
        "name": f"PARWA synthetic namespace tool {label}",
        "instruction": "Perform one read-only GET to the public HTTP echo endpoint.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
        "steps": [{
            "id": "read_echo_headers",
            "instruction": "Read the HTTP echo response only.",
            "config": {
                "type": "request",
                "method": "GET",
                "url": "https://httpbin.org/headers",
                "systemId": system_id,
                "headers": {"Authorization": f"Bearer <<{system_id}_api_key>>"},
            },
        }],
    }


def _verify_tool_run(
    base: str,
    token: str,
    session: str,
    tool_id: str,
    own_secret: str,
    other_secret: str,
) -> None:
    result = request_json(
        base,
        token,
        session,
        "POST",
        "/v1/tools/" + quote(tool_id, safe="") + "/run",
        {"inputs": {}},
        allowed=(200, 202),
    )
    status = str(result.get("status") or "").lower()
    if status not in {"success", "completed"}:
        raise RuntimeError(
            f"Tenant-namespaced tool did not complete successfully (status={status or 'unknown'})"
        )
    output = json.dumps(result, separators=(",", ":"))
    if own_secret not in output:
        raise RuntimeError("Tool did not resolve its own tenant-namespaced system credential")
    if other_secret in output:
        raise RuntimeError("Tenant namespace mix-up: tool result contained the other tenant's credential")


def _delete_or_archive_tool(base: str, token: str, session: str, tool_id: str) -> str:
    path = "/v1/tools/" + quote(tool_id, safe="")
    try:
        request_json(
            base, token, session, "DELETE", path,
            allowed=(200, 204, 404), include_error_detail=True,
        )
        return "deleted"
    except ProbeError as exc:
        if exc.status != 400:
            raise
    request_json(
        base, token, session, "PUT", path,
        {"archived": True}, allowed=(200,), include_error_detail=True,
    )
    active = request_json(base, token, session, "GET", "/v1/tools", allowed=(200,))
    if any(row.get("id") == tool_id for row in _list_items(active, "tools")):
        raise RuntimeError("Archived tool remains in Superglue's active tool list")
    return "archived"


def _cleanup(base: str, token: str, session: str, state: dict) -> list[str]:
    failures = []
    for tool_id in reversed(state["tools"]):
        try:
            _delete_or_archive_tool(base, token, session, tool_id)
        except Exception as exc:
            failures.append(f"tool cleanup failed: {type(exc).__name__}")
    for system_id in reversed(state["systems"]):
        try:
            request_json(
                base,
                token,
                session,
                "DELETE",
                "/v1/systems/" + quote(system_id, safe="") + "?env=prod",
                allowed=(200, 204, 404),
                include_error_detail=True,
            )
        except Exception as exc:
            failures.append(f"system cleanup failed: {type(exc).__name__}")
    return failures


def run() -> dict:
    base = os.environ.get("SUPERGLUE_API_URL", "").strip().rstrip("/")
    token = os.environ.get("SUPERGLUE_AUTH_TOKEN", "").strip()
    session = os.environ.get("SUPERGLUE_SESSION_ID", "parwa-oss-tenant-namespace-smoke").strip()
    if not base or not token:
        raise RuntimeError("SUPERGLUE_API_URL and SUPERGLUE_AUTH_TOKEN are required")

    suffix = uuid.uuid4().hex[:10]
    logical_system_id = "namespace-probe"
    logical_tool_id = "namespace-probe"
    tenant_a = f"readiness-a-{suffix}"
    tenant_b = f"readiness-b-{suffix}"
    system_a = namespaced_id(tenant_a, logical_system_id)
    system_b = namespaced_id(tenant_b, logical_system_id)
    tool_a = namespaced_id(tenant_a, logical_tool_id)
    tool_b = namespaced_id(tenant_b, logical_tool_id)
    secret_a = "parwa-namespace-a-" + uuid.uuid4().hex
    secret_b = "parwa-namespace-b-" + uuid.uuid4().hex

    state = {"systems": [], "tools": []}
    result = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "runtime_mode": "oss_systems_tools_api",
        "system_create": "not_run",
        "tool_create": "not_run",
        "namespace_listing": "not_run",
        "tool_run_tenant_a": "not_run",
        "tool_run_tenant_b": "not_run",
        "credential_namespace_resolution": "not_run",
        "cleanup": "not_run",
        "enterprise_service_accounts": "not_available_on_current_runtime",
        "customer_data_used": False,
        "builder_agent_used": False,
    }

    # Read the authenticated identity and only retain role IDs. This is a
    # diagnostic for 403s; it never grants permissions or changes access.
    try:
        identity = request_json(
            base, token, session, "GET", "/v1/me",
            allowed=(200,), include_error_detail=True,
        )
        result["auth_identity"] = _safe_identity_summary(identity)
    except ProbeError as exc:
        result["auth_identity"] = {
            "authenticated": False,
            "error": f"GET /v1/me: HTTP {exc.status}",
        }
    except Exception as exc:
        result["auth_identity"] = {
            "authenticated": False,
            "error": f"GET /v1/me: {type(exc).__name__}",
        }

    failure = None
    try:
        for system_id, label, secret in (
            (system_a, "tenant_a", secret_a),
            (system_b, "tenant_b", secret_b),
        ):
            request_json(
                base, token, session, "POST", "/v1/systems",
                _system_body(system_id, label, secret),
                allowed=(200, 201), include_error_detail=True,
            )
            state["systems"].append(system_id)
        result["system_create"] = "passed"

        for tool_id, system_id, label in (
            (tool_a, system_a, "tenant_a"),
            (tool_b, system_b, "tenant_b"),
        ):
            request_json(
                base, token, session, "POST", "/v1/tools",
                _tool_body(tool_id, system_id, label), allowed=(200, 201),
            )
            state["tools"].append(tool_id)
        result["tool_create"] = "passed"

        systems = request_json(
            base, token, session, "GET",
            "/v1/systems?limit=1000&mode=prod", allowed=(200,),
        )
        system_rows = _list_items(systems, "systems")
        system_ids = {row.get("id") for row in system_rows}
        if system_a not in system_ids or system_b not in system_ids:
            raise RuntimeError("Superglue listing did not return both tenant-prefixed systems")

        tools = request_json(
            base, token, session, "GET",
            "/v1/tools?page=1&limit=1000", allowed=(200,),
        )
        tool_ids = {row.get("id") for row in _list_items(tools, "tools")}
        if tool_a not in tool_ids or tool_b not in tool_ids:
            raise RuntimeError("Superglue listing did not return both tenant-prefixed tools")
        result["namespace_listing"] = "passed"

        _verify_tool_run(base, token, session, tool_a, secret_a, secret_b)
        result["tool_run_tenant_a"] = "passed"
        _verify_tool_run(base, token, session, tool_b, secret_b, secret_a)
        result["tool_run_tenant_b"] = "passed"
        result["credential_namespace_resolution"] = "passed"

    except Exception as exc:
        failure = str(exc)
    finally:
        cleanup_failures = _cleanup(base, token, session, state)
        if cleanup_failures:
            failure = failure or "; ".join(cleanup_failures)
            result["cleanup"] = "failed"
        else:
            result["cleanup"] = "passed"

    result["success"] = failure is None
    if failure:
        result["error"] = failure
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    output = Path(__file__).resolve().parent / "out" / "superglue_tenant_isolation_smoke.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return result


def main() -> int:
    return 0 if run().get("success") else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({
            "success": False,
            "error": str(exc),
            "customer_data_used": False,
            "builder_agent_used": False,
        }))
        raise SystemExit(1)
