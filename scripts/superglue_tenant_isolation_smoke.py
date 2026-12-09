#!/usr/bin/env python3
"""Live Superglue customer-account isolation test with synthetic data only.

Checks the current tenant service-account API: two service accounts create
separate connections for the same system ID, then run the same shared,
read-only tool. Each result must contain only that account's synthetic secret.
All temporary objects are deleted in finally blocks.
"""
from __future__ import annotations

import json
import os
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
    import re
    detail = re.sub(
        r"(?i)(authorization|api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*[^,\s}]+",
        r"\1=[REDACTED]", detail,
    )
    return detail[:180]


def request_json(base: str, token: str, session: str, method: str, path: str,
                 body=None, allowed=(200,), include_error_detail=False) -> dict:
    payload = None if body is None else json.dumps(body).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {token}",
        "x-session-id": session,
    }
    if payload is not None:
        headers["Content-Type"] = "application/json"
    request = Request(base.rstrip("/") + path, data=payload, method=method, headers=headers)
    try:
        with urlopen(request, timeout=45) as response:
            status, raw = response.status, response.read().decode("utf-8")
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
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{method} {path}: response was not JSON") from exc
    return parsed if isinstance(parsed, dict) else {"data": parsed}


def _data(payload: dict) -> dict:
    value = payload.get("data", payload)
    if isinstance(value, dict) and isinstance(value.get("data"), dict):
        value = value["data"]
    return value if isinstance(value, dict) else {}


def _list_items(payload: dict, collection: str) -> list[dict]:
    value = payload.get("data", payload)
    if isinstance(value, dict):
        value = value.get(collection) or value.get("items") or []
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _create_service_account(base: str, admin_key: str, session: str, name: str,
                            state: dict) -> dict:
    response = request_json(
        base, admin_key, session, "POST", "/v1/service-accounts",
        {"name": name}, allowed=(200, 201),
    )
    data = _data(response)
    account_data = data.get("serviceAccount") if isinstance(data.get("serviceAccount"), dict) else {}
    service_account_id = account_data.get("id") or data.get("id")
    api_key = data.get("apiKey") or data.get("api_key")
    account = {"id": str(service_account_id)} if service_account_id else {}
    if account:
        # Track the ID before validating the one-time key so cleanup can still
        # remove an account if Superglue returns a malformed partial response.
        state["accounts"].append(account)
    if not service_account_id or not api_key:
        raise RuntimeError("Superglue service-account creation did not return an ID and one-time API key")
    account["api_key"] = str(api_key)
    return account


def _connection_details(payload: dict) -> dict:
    data = _data(payload)
    connection = data.get("connection") if isinstance(data.get("connection"), dict) else data
    connection_id = connection.get("id") or connection.get("connectionId")
    if not connection_id:
        raise RuntimeError("Superglue connection creation did not return a connection ID")
    return connection


def _assert_connection_key(base: str, account: dict, session: str, system_id: str) -> dict:
    result = request_json(
        base, account["api_key"], session, "GET",
        "/v1/connections?systemId=" + quote(system_id, safe=""),
        allowed=(200,),
    )
    connections = _list_items(result, "connections")
    matching = [
        row for row in connections
        if row.get("systemId") == system_id or row.get("id") == account.get("connection_id")
    ]
    if not matching:
        raise RuntimeError("Service account could not list its own connection for the test system")
    connection = matching[0]
    credential_keys = connection.get("credentialKeys") or []
    has_key = any(
        isinstance(item, dict)
        and (item.get("key") == "api_key" or item.get("name") == "api_key")
        and item.get("hasValue") is True
        for item in credential_keys
    )
    if not has_key:
        raise RuntimeError("Connection status did not confirm api_key hasValue=true")
    serialized = json.dumps(result, separators=(",", ":"))
    if account["synthetic_secret"] in serialized:
        raise RuntimeError("Superglue exposed the raw connection secret in the connection listing")
    return connection


def _run_shared_tool(base: str, account: dict, session: str, tool_id: str,
                     expected_secret: str, other_secret: str) -> None:
    result = request_json(
        base, account["api_key"], session, "POST",
        "/v1/tools/" + quote(tool_id, safe="") + "/run",
        {"inputs": {}}, allowed=(200, 202),
    )
    status = str(result.get("status") or "").lower()
    if status not in {"success", "completed"}:
        raise RuntimeError(f"Service-account tool run did not succeed (status={status or 'unknown'})")
    serialized = json.dumps(result.get("data"), separators=(",", ":"))
    if expected_secret not in serialized:
        raise RuntimeError("Tool result did not use this service account's own saved connection secret")
    if other_secret in serialized:
        raise RuntimeError("Cross-customer credential leak: tool result contained the other service account's secret")


def _delete_or_archive_tool(base: str, admin_key: str, session: str, tool_id: str) -> None:
    path = "/v1/tools/" + quote(tool_id, safe="")
    try:
        request_json(base, admin_key, session, "DELETE", path, allowed=(200, 204, 404))
        return
    except ProbeError as exc:
        if exc.status != 400:
            raise
    request_json(base, admin_key, session, "PUT", path, {"archived": True}, allowed=(200,), include_error_detail=True)
    active_tools = request_json(base, admin_key, session, "GET", "/v1/tools", allowed=(200,))
    if any(row.get("id") == tool_id for row in _list_items(active_tools, "tools")):
        raise RuntimeError("Archived tool remains in Superglue's active tool list")


def _cleanup(base: str, admin_key: str, session: str, state: dict) -> list[str]:
    failures = []
    for account in reversed(state["accounts"]):
        # Discover the connection from the service account if the create response
        # did not expose an ID, then try the customer key before the admin key.
        connection_id = account.get("connection_id")
        # A newly created account without a returned API key cannot own any
        # probe connection yet; it is still safe to remove directly as admin.
        connection_lookup_ok = bool(connection_id) or not account.get("api_key")
        if not connection_id and account.get("api_key") and state.get("system_id"):
            try:
                listing = request_json(
                    base, account["api_key"], session, "GET",
                    "/v1/connections?systemId=" + quote(state["system_id"], safe=""),
                    allowed=(200,),
                )
                rows = _list_items(listing, "connections")
                connection_id = next(
                    (row.get("id") for row in rows if row.get("id")), None
                )
                connection_lookup_ok = True
            except Exception:
                connection_lookup_ok = False
        if not connection_lookup_ok:
            failures.append("connection lookup failed; service account retained for safe manual cleanup")
            continue
        if connection_id:
            path = "/v1/connections/" + quote(str(connection_id), safe="")
            deleted = False
            for token in (account.get("api_key"), admin_key):
                if not token:
                    continue
                try:
                    request_json(base, token, session, "DELETE", path, allowed=(200, 204, 404), include_error_detail=True)
                    deleted = True
                    break
                except Exception:
                    continue
            if not deleted:
                # Keep the owning account rather than deleting it and orphaning
                # the connection under the administrator.
                failures.append("connection cleanup failed; service account retained for safe manual cleanup")
                continue
        account_id = account.get("id")
        if account_id:
            try:
                request_json(
                    base, admin_key, session, "DELETE",
                    "/v1/service-accounts/" + quote(account_id, safe=""),
                    allowed=(200, 204, 404), include_error_detail=True,
                )
            except Exception as exc:
                failures.append(f"service-account cleanup failed: {type(exc).__name__}")
    if state.get("tool_id"):
        try:
            _delete_or_archive_tool(base, admin_key, session, state["tool_id"])
        except Exception as exc:
            failures.append(f"tool cleanup failed: {type(exc).__name__}")
    if state.get("system_id"):
        try:
            request_json(
                base, admin_key, session, "DELETE",
                "/v1/systems/" + quote(state["system_id"], safe="") + "?env=prod",
                allowed=(200, 204, 404), include_error_detail=True,
            )
        except Exception as exc:
            failures.append(f"system cleanup failed: {type(exc).__name__}")
    return failures


def run() -> dict:
    base = os.environ.get("SUPERGLUE_API_URL", "").strip().rstrip("/")
    admin_key = os.environ.get("SUPERGLUE_AUTH_TOKEN", "").strip()
    session = os.environ.get("SUPERGLUE_SESSION_ID", "parwa-tenant-isolation-smoke").strip()
    if not base or not admin_key:
        raise RuntimeError("SUPERGLUE_API_URL and SUPERGLUE_AUTH_TOKEN are required")

    suffix = uuid.uuid4().hex[:12]
    system_id = "parwa-readiness-" + suffix
    tool_id = "parwa-readiness-" + suffix
    state = {"accounts": [], "system_id": system_id, "tool_id": tool_id}
    result = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "service_account_feature": "not_run",
        "tenant_connection_create": "not_run",
        "tenant_connection_status": "not_run",
        "service_account_tool_execution": "not_run",
        "credential_isolation": "not_run",
        "cleanup": "not_run",
        "customer_data_used": False,
        "builder_agent_used": False,
    }
    failure = None
    try:
        # A shared provider definition and shared tool are created by the admin.
        system_body = {
            "id": system_id,
            "name": "PARWA synthetic tenant isolation probe",
            "url": "https://httpbin.org",
            "credentials": {},
            "specificInstructions": "Synthetic readiness probe; read-only GET only.",
            "icon": "",
            "metadata": {"parwa_readiness_probe": True},
            "environment": "prod",
            "multiTenancyMode": "disabled",
            "templateName": "",
        }
        request_json(base, admin_key, session, "POST", "/v1/systems", system_body, (200, 201))
        tool = {
            "id": tool_id,
            "name": "PARWA synthetic tenant credential isolation probe",
            "instruction": "Perform one read-only GET to httpbin.org/headers using the current customer's connection credential.",
            "inputSchema": {"type": "object", "properties": {}, "required": []},
            "steps": [{
                "id": "read_echo_headers",
                "instruction": "Read the public HTTP echo response only.",
                "config": {
                    "type": "request",
                    "method": "GET",
                    "url": "https://httpbin.org/headers",
                    "systemId": system_id,
                    "headers": {"X-Parwa-Readiness-Key": f"<<{system_id}_api_key>>"},
                },
            }],
        }
        request_json(base, admin_key, session, "POST", "/v1/tools", tool, (200, 201))

        for label in ("A", "B"):
            account = _create_service_account(
                base, admin_key, session,
                f"PARWA readiness {suffix} customer {label}", state,
            )
            account["label"] = label
            account["synthetic_secret"] = "parwa-" + label.lower() + "-" + uuid.uuid4().hex
        result["service_account_feature"] = "passed"

        for account in state["accounts"]:
            connection = request_json(
                base, account["api_key"], session, "POST", "/v1/connections",
                {
                    "systemId": system_id,
                    "name": f"PARWA synthetic readiness customer {account['label']}",
                    "url": "https://httpbin.org",
                    "authentication": {"type": "api_key"},
                    "credentials": {"api_key": account["synthetic_secret"]},
                },
                allowed=(200, 201),
            )
            details = _connection_details(connection)
            account["connection_id"] = str(details["id"])
        result["tenant_connection_create"] = "passed"

        for account in state["accounts"]:
            verified_connection = _assert_connection_key(base, account, session, system_id)
            account["connection_id"] = str(verified_connection.get("id") or account["connection_id"])
        result["tenant_connection_status"] = "passed"

        first, second = state["accounts"]
        try:
            _run_shared_tool(
                base, first, session, tool_id,
                first["synthetic_secret"], second["synthetic_secret"],
            )
            _run_shared_tool(
                base, second, session, tool_id,
                second["synthetic_secret"], first["synthetic_secret"],
            )
        except ProbeError as exc:
            if exc.status in (401, 403):
                raise RuntimeError(
                    "Superglue denied the service-account tool run. Configure Access Rules → "
                    "Service account role → Viewer access for tools, then rerun this workflow."
                ) from exc
            raise
        result["service_account_tool_execution"] = "passed"
        result["credential_isolation"] = "passed"

    except ProbeError as exc:
        if exc.status == 404 and exc.path == "/v1/service-accounts":
            failure = (
                "The connected Superglue runtime does not expose service-account creation. "
                "Service accounts are an Enterprise feature; use a Superglue Enterprise deployment "
                "with the service-account API enabled before claiming per-customer credential isolation."
            )
        elif exc.status in (401, 403) and exc.path == "/v1/service-accounts":
            failure = (
                "Superglue rejected service-account provisioning. Confirm the Enterprise "
                "service-account feature is enabled and SUPERGLUE_AUTH_TOKEN is a full-access admin key."
            )
        elif exc.status == 404 and exc.path == "/v1/connections":
            failure = (
                "The connected Superglue runtime does not expose the customer-scoped /v1/connections API. "
                "The current PARWA systems-only integration path cannot provide service-account isolation."
            )
        else:
            failure = str(exc)
    except Exception as exc:
        failure = str(exc)
    finally:
        cleanup_failures = _cleanup(base, admin_key, session, state)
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
    result = run()
    return 0 if result.get("success") else 1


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
