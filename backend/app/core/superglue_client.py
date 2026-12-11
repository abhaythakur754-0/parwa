"""
Superglue Client — PARWA's bridge to Superglue integration platform.

Superglue handles ALL API connections (public + private + custom).
PARWA's LLM decides what to do → Superglue executes it.

Flow:
  1. PARWA LLM: "Customer wants refund → call payment-refund-by-email tool"
  2. Superglue: POST /v1/tools/{toolId}/run with {"inputs": {customerEmail: "..."}}
  3. Superglue executes multi-step chain: find customer → list txn → refund → email
  4. Returns result to PARWA LLM → tells customer "Refund processed"

Multi-step template syntax (proven working):
  - Tool input reference:        <<customerEmail>>
  - Step result (arrow fn):      <<(sourceData) => 'https://api.x.com/' + sourceData.stepId.data.path>>
  - For Paddle (wraps in data[]): sourceData.stepId.data.data[0].id (DOUBLE .data)
  - For Stripe (flat response):  sourceData.stepId.data.id (single .data)
  - ALWAYS end templates with >> (DOUBLE chevron)

Execution endpoint:
  POST /v1/tools/{toolId}/run    — execute a saved tool (sync, returns full result)
  POST /v1/tools/run             — execute by providing full tool config inline
  POST /v1/runs                  — only for LOGGING a run record (NOT execution)

Env vars (set on Render — one URL is enough, the rest derive from it):
  SUPERGLUE_API_URL=https://<your-superglue-host>/sgapi
  SUPERGLUE_AUTH_TOKEN=<required backend runtime secret>
  SUPERGLUE_LLM_API_KEY=<optional; only for the separate Superglue LLM lane>

The Superglue URL and backend API token must be explicitly supplied by each
deployment. PARWA never defaults to a preview or sandbox host. The optional
SUPERGLUE_LLM_API_KEY is not required to create, store, or verify integrations.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from typing import Any, Dict, List, Optional

import httpx
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

logger = logging.getLogger("parwa.superglue_client")

HTTP_TIMEOUT = 30.0


# Superglue hosts are deployment configuration. Never fall back to a preview service.
DEFAULT_SUPERGLUE_URL = ""
DEFAULT_SUPERGLUE_QUEUE_URL = ""
DEFAULT_SUPERGLUE_STATUS_URL = ""
DEFAULT_SUPERGLUE_CORE_URL = ""

# Superglue's optional hosted LLM lane is independent of connector management.
DEFAULT_SUPERGLUE_LLM_URL = ""
DEFAULT_SUPERGLUE_LLM_MODEL = "open-mistral-7b"

# Legacy gateway ports (kept for import compatibility; no longer appended
# to URLs — the new global stack is reached directly over HTTPS).


def _session_headers() -> dict:
    """Extra routing headers the Superglue host may require.

    The gateway in front of the current Superglue sandbox (Alibaba Cloud
    Function Compute) rejects any request without an `x-session-id`
    header (HTTP 400, session affinity). The value is routing metadata, not
    a credential. Deployments can override the default through the env.
    """
    session_id = os.environ.get("SUPERGLUE_SESSION_ID", "").strip() or "parwa-runtime"
    return {"x-session-id": session_id}


def _get_tenant_api_key(tenant_id: Optional[str]) -> str:
    """Legacy Enterprise helper retained for old tenant-account records."""
    if not tenant_id:
        return ""
    try:
        from database.base import SessionLocal
        from app.core.superglue_tenant_accounts import get_tenant_api_key

        db = SessionLocal()
        try:
            return get_tenant_api_key(db, str(tenant_id)) or ""
        finally:
            db.close()
    except Exception as exc:
        logger.error("superglue_tenant_key_lookup_failed: %s", str(exc)[:160])
        return ""


def _get_config() -> tuple[str, str]:
    """Get a validated, explicitly configured Superglue URL and backend token."""
    url = os.environ.get("SUPERGLUE_API_URL", "").strip().rstrip("/")
    token = os.environ.get("SUPERGLUE_AUTH_TOKEN", "").strip()
    if url:
        parsed = urlparse(url)
        local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            (parsed.scheme != "https" and not local_http)
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            logger.error("SUPERGLUE_API_URL must be an HTTPS endpoint (HTTP is allowed only for localhost).")
            url = ""
    if not url:
        logger.error("SUPERGLUE_API_URL is not configured — Superglue calls are disabled.")
    if not token:
        logger.error("SUPERGLUE_AUTH_TOKEN is empty — Superglue calls are disabled.")
    return url, token


def _stack_root() -> str:
    """Root of the Superglue stack (scheme + host) from the effective API URL.

    SUPERGLUE_API_URL points at the core API, e.g. https://host/sgapi.
    The queue/status services live under the SAME host at /sgq/*, so the
    root (the URL minus its trailing /sgapi) is all we need to rebuild
    them. This makes a tunnel swap a ONE-env-var change on Render: set
    SUPERGLUE_API_URL and queue/status/core follow automatically.

    If the URL doesn't end in /sgapi it is used as the root as-is (the
    new stack contract: /sgapi/v1/* core, /sgq/* queue).
    """
    url, _ = _get_config()
    if url.endswith("/sgapi/"):
        url = url[: -len("/")]
    if url.endswith("/sgapi"):
        url = url[: -len("/sgapi")]
    return url.rstrip("/")


def _get_queue_url() -> str:
    """Queue service URL. SUPERGLUE_QUEUE_URL wins if set; else derive
    from SUPERGLUE_API_URL so a new tunnel host needs only one env var."""
    explicit = os.environ.get("SUPERGLUE_QUEUE_URL", "").strip()
    if explicit:
        return explicit
    url, _ = _get_config()
    return _stack_root() + "/sgq/jobs" if url else ""


def _get_status_url() -> str:
    """Status polling URL. SUPERGLUE_STATUS_URL wins if set; else derive
    from SUPERGLUE_API_URL so a new tunnel host needs only one env var."""
    explicit = os.environ.get("SUPERGLUE_STATUS_URL", "").strip()
    if explicit:
        return explicit
    url, _ = _get_config()
    return _stack_root() + "/sgq/jobs" if url else ""


def _get_core_url() -> str:
    """Core API URL (for running tools). SUPERGLUE_CORE_URL wins if set;
    else derive from SUPERGLUE_API_URL so a new tunnel host needs only
    one env var."""
    explicit = os.environ.get("SUPERGLUE_CORE_URL", "").strip()
    if explicit:
        return explicit
    url, _ = _get_config()
    return _stack_root() + "/sgapi/v1/tools" if url else ""


def _get_llm_url() -> str:
    """Superglue LLM chat-completions URL. SUPERGLUE_LLM_URL wins if set;
    else derive from SUPERGLUE_API_URL (same one-var swap as above)."""
    explicit = os.environ.get("SUPERGLUE_LLM_URL", "").strip()
    if explicit:
        return explicit
    url, _ = _get_config()
    return _stack_root() + "/sgai/v1/chat/completions" if url else ""


def _get_llm_key() -> str:
    """Superglue LLM API key. The environment is the only credential source."""
    key = os.environ.get("SUPERGLUE_LLM_API_KEY", "").strip()
    if not key:
        logger.error(
            "SUPERGLUE_LLM_API_KEY is not set — Superglue LLM lane DISABLED (fail-closed)."
        )
    return key


def _get_llm_model() -> str:
    """Superglue LLM model id. SUPERGLUE_LLM_MODEL wins if set."""
    return os.environ.get("SUPERGLUE_LLM_MODEL", DEFAULT_SUPERGLUE_LLM_MODEL).strip()


def is_configured() -> bool:
    """Check if Superglue is configured."""
    url, token = _get_config()
    return bool(url and token)


# ── Per-tenant tool isolation ─────────────────────────────────────────
# Superglue stores tools by their string ID globally. To prevent Tenant A
# from calling Tenant B's tools (e.g. calling Tenant B's refund tool with
# Tenant A's customer email), we prefix every tool ID with the tenant's UUID.
#
# Format: "tenant_{company_id}__{tool_name}"
#   - company_id is the tenant's UUID (e.g. "abc-123-def")
#   - tool_name is the human-readable name (e.g. "payment-refund-by-email")
#   - Separator is "__" (double underscore) — never appears in UUIDs
#
# Examples:
#   raw_tool_id = "payment-refund-by-email"
#   tenant_id = "abc-123"
#   → namespaced = "tenant_abc-123__payment-refund-by-email"
#
# When PARWA's Node 5 routes a ticket to an agent, it uses the agent's
# stored superglue_tool_id (already namespaced at creation time). When
# PARWA calls execute_tool() directly with a generic tool_id, it passes
# tenant_id so the namespacing happens automatically.


def namespaced_tool_id(tool_id: str, tenant_id: str) -> str:
    """Construct a tenant-namespaced Superglue tool ID.

    If the tool_id is ALREADY namespaced (starts with "tenant_"), return as-is.
    Otherwise prefix with "tenant_{tenant_id}__".

    This prevents Tenant A from calling Tenant B's tools on the shared
    Superglue server.
    """
    if not tenant_id:
        return tool_id  # administrative callers without tenant scope use raw IDs
    tenant_prefix = f"tenant_{tenant_id}__"
    if tool_id.startswith("tenant_") and "__" in tool_id:
        if not tool_id.startswith(tenant_prefix):
            raise ValueError("Tool ID belongs to a different tenant namespace")
        return tool_id
    return f"{tenant_prefix}{tool_id}"


async def list_tools(tenant_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """List only tools namespaced to the authenticated PARWA tenant."""
    if not tenant_id or not is_configured():
        return []
    url, token = _get_config()
    if not url or not token:
        return []
    prefix = f"tenant_{tenant_id}__"

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            res = await client.get(
                f"{url}/v1/tools",
                headers={"Authorization": f"Bearer {token}", **_session_headers()},
                params={"page": 1, "limit": 1000},
            )
        if res.status_code == 200:
            payload = res.json()
            data = payload.get("data", []) if isinstance(payload, dict) else []
            if isinstance(data, dict):
                data = data.get("tools", [])
            if not isinstance(data, list):
                return []
            return [
                tool for tool in data
                if isinstance(tool, dict) and str(tool.get("id", "")).startswith(prefix)
            ]
        logger.warning("superglue_list_tools status=%d", res.status_code)
        return []
    except Exception as exc:
        logger.warning("superglue_list_tools error: %s", str(exc)[:200])
        return []


async def verify_tool_exists(tool_id: str, tenant_id: Optional[str] = None) -> bool:
    """Check if a tool actually exists on the Superglue server before calling it.

    This prevents broken calls when Superglue server is reset (all tools disappear).
    Without this check, Node 5 would call execute_tool() on a non-existent tool
    → fail → fall back to LLM → wasted time + potential wrong answer.

    Uses tenant-namespaced tool_id (same as execute_tool).

    Returns True if tool exists + is not archived. False otherwise.
    """
    if not is_configured() or not tenant_id:
        return False

    url, token = _get_config()
    if not url or not token:
        return False
    try:
        actual_tool_id = namespaced_tool_id(tool_id, tenant_id)
    except ValueError:
        return False

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.get(
                f"{url}/v1/tools/{actual_tool_id}",
                headers={"Authorization": f"Bearer {token}", **_session_headers()},
            )
        if res.status_code == 200:
            tool = res.json()
            if isinstance(tool, dict) and isinstance(tool.get("data"), dict):
                tool = tool["data"]
            if not isinstance(tool, dict) or tool.get("id") != actual_tool_id:
                return False
            if tool.get("archived", False):
                logger.warning("verify_tool_exists: tool %s is archived", actual_tool_id[:50])
                return False

            # Migrate tools created before the OSS switch. The old Enterprise
            # flow stored raw provider system IDs because each service account
            # supplied isolation. Rewrite only after confirming that this
            # tenant has the equivalent namespaced OSS System record.
            steps = tool.get("steps") or []
            changed = False
            for step in steps:
                config = step.get("config") if isinstance(step, dict) else None
                if not isinstance(config, dict) or not config.get("systemId"):
                    continue
                old_system_id = str(config["systemId"])
                try:
                    scoped_system_id = namespaced_system_id(old_system_id, tenant_id)
                except ValueError:
                    return False
                if scoped_system_id == old_system_id:
                    continue
                system_result = await _fetch_system_record(old_system_id, tenant_id)
                if not system_result.get("success"):
                    logger.warning(
                        "verify_tool_exists: tenant system missing during tool migration tenant=%s tool=%s system=%s",
                        str(tenant_id)[:16], actual_tool_id[:48], old_system_id[:48],
                    )
                    return False
                config["systemId"] = scoped_system_id
                changed = True

            if changed:
                async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
                    update = await client.put(
                        f"{url}/v1/tools/{quote(actual_tool_id, safe='')}",
                        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", **_session_headers()},
                        json={"steps": steps},
                    )
                if update.status_code != 200:
                    logger.warning(
                        "verify_tool_exists: could not migrate legacy tool %s (HTTP %s)",
                        actual_tool_id[:50], update.status_code,
                    )
                    return False
            return True
        # 404 or other → tool doesn't exist
        return False
    except Exception as exc:
        # Never mark an unverified tool as production-ready or execute it blindly.
        logger.warning("verify_tool_exists_error: %s", str(exc)[:100])
        return False


async def get_tenant_tool_ids(tenant_id: Optional[str] = None) -> set:
    """Return the set of tool ids that BELONG to this tenant.

    Tools saved via generate_tool_for_agent(tenant_id=...) are stored as
    "tenant_{tenant_id}__{name}". This helper lists the Superglue server,
    keeps only ids carrying THIS tenant's namespace, and strips the prefix
    so callers can compare RAW ids (as an LLM would output them) against
    what actually exists.

    Returns BOTH forms per tool (raw + namespaced) so either style matches:
        {"order-status-check", "tenant_52bb..__order-status-check", ...}

    Never raises; on any error returns an empty set (caller then refuses
    to execute — safe default for multi-tenant isolation).
    """
    if not tenant_id:
        return set()
    prefix = f"tenant_{tenant_id}__"
    try:
        tools = await list_tools(tenant_id)
    except Exception as exc:
        logger.warning("get_tenant_tool_ids error: %s", str(exc)[:200])
        return set()
    ids: set = set()
    for tool in tools:
        if tool.get("archived", False):
            continue
        tid = tool.get("id", "") or ""
        if tid.startswith(prefix):
            ids.add(tid)
            ids.add(tid[len(prefix):])  # raw form too
    return ids


async def list_systems(tenant_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """List only systems that belong to the authenticated PARWA tenant."""
    if not tenant_id:
        return []
    return await list_tenant_systems(str(tenant_id))


async def execute_tool(
    tool_id: str,
    input_data: Dict[str, Any],
    tenant_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    safety_level: str = "unknown",
) -> Dict[str, Any]:
    """Execute a Superglue tool (sync — waits for full multi-step chain to complete).

    Args:
        tool_id: The Superglue tool ID (e.g. "payment-refund-by-email")
        input_data: Input parameters (e.g. {"customerEmail": "john@gmail.com"})
        tenant_id: REQUIRED authenticated tenant ID. The tool_id is namespaced
            as "tenant_{tenant_id}__{tool_id}". The backend-only OSS API key
            executes the tool; the namespace selects this tenant's System records.

    Returns:
        {success: bool, data: dict, error: str, run_id: str, step_results: list}

    Important:
        - The API field is "inputs" (PLURAL), not "input".
        - Sync mode returns the FULL result inline (no need to poll /v1/runs/{id}).
        - For multi-step tools, this waits for ALL steps to complete (~3-10s typical).
        - For async mode (long-running tools), pass options.async=true and poll separately.
        - Tenant isolation: tenant_id is mandatory; System and tool IDs are scoped to it.
    """
    url, token = _get_config()
    if not tenant_id:
        return {"success": False, "error": "Tenant context is required for tool execution"}
    if not url or not token:
        return {"success": False, "error": "Superglue backend credentials are unavailable"}
    if safety_level not in {"read", "sensitive_pii"} and not idempotency_key:
        return {
            "success": False,
            "error": "An idempotency key is required for non-read tool execution",
        }

    # ── Per-tenant tool isolation (CRITICAL for multi-tenant security) ──
    # Without this, Tenant A could call Tenant B's tools by guessing the tool_id.
    # Format: tenant_{uuid}__{tool_name} — Superglue stores tools by this ID.
    if tenant_id:
        actual_tool_id = namespaced_tool_id(tool_id, tenant_id)
    else:
        actual_tool_id = tool_id

    # ── DB-BACKED QUEUE: persist before HTTP call (survives Render restart) ──
    # User vision: 'and other data also' — same pattern as LLM queue
    import uuid as _uuid
    import json as _json
    from shared.utils.token_encryption import encrypt_token
    _call_id = str(_uuid.uuid4())
    _call_persisted = False
    try:
        from database.base import SessionLocal
        from database.models.core import SuperglueCallQueue
        _qdb = SessionLocal()
        try:
            if tenant_id and _qdb.bind and _qdb.bind.dialect.name == "postgresql":
                from sqlalchemy import text as _tenant_sql
                _qdb.execute(
                    _tenant_sql("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
                    {"tenant_id": tenant_id},
                )
            _qrow = SuperglueCallQueue(
                id=_call_id,
                company_id=tenant_id,
                tool_id=actual_tool_id,
                input_data=encrypt_token(_json.dumps(input_data)),
                idempotency_key=idempotency_key,
                safety_level=safety_level,
                status="in_progress",
                max_retries=2,
            )
            _qdb.add(_qrow)
            _qdb.commit()
            _call_persisted = True
        finally:
            _qdb.close()
    except Exception as persist_exc:
        logger.error("superglue_call_persist_failed; refusing external execution: %s", str(persist_exc)[:200])

    if not _call_persisted:
        return {
            "success": False,
            "error": "Durable tenant call queue is unavailable; action was not executed",
        }

    # Do not contact Superglue until PARWA has durably recorded this call.
    # Then verify both the tool and its tenant-owned system references.
    if not await verify_tool_exists(actual_tool_id, tenant_id=tenant_id):
        _mark_superglue_call_failed(
            _call_id,
            "Tool is unavailable or its tenant integration is not connected; action was not executed",
            tenant_id,
        )
        return {
            "success": False,
            "error": "Tool is unavailable or its tenant integration is not connected; action was not executed",
        }

    try:
        # Sync execution — waits for the full multi-step chain to complete.
        # Body MUST use "inputs" (plural) — confirmed in Superglue source code:
        # packages/core/api/tools.ts line 381: payload: body?.inputs
        payload = {"inputs": input_data}

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            **_session_headers(),
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            # Shape A (new stack, verified live 2026-09-07):
            #   POST /v1/tools/{toolId}/run  → 200 {status, data, stepResults}
            res = await client.post(
                f"{_get_core_url()}/{actual_tool_id}/run",
                headers=headers,
                json=payload,
            )
            # Shape B fallback (deployments without the per-tool route):
            #   GET tool config, then POST /v1/tools/run with inline config.
            if res.status_code == 404:
                cfg_res = await client.get(
                    f"{_get_core_url()}/{actual_tool_id}", headers=headers
                )
                if cfg_res.status_code == 200:
                    tool_cfg = cfg_res.json()
                    if isinstance(tool_cfg, dict) and "data" in tool_cfg:
                        tool_cfg = tool_cfg["data"]
                    res = await client.post(
                        f"{_get_core_url()}/run",
                        headers=headers,
                        json={"tool": tool_cfg, "payload": input_data},
                    )

        if res.status_code in (200, 202):
            result = res.json()
            status = str(result.get("status", "unknown")).lower()
            run_id = result.get("runId", "")
            step_results = result.get("stepResults", []) or []

            # Sync success — result.data is the final output (after outputTransform)
            if status == "success":
                # ── SUCCESS: delete from queue (user's 'delete that' vision) ──
                if _call_persisted:
                    _delete_superglue_call_row(_call_id, tenant_id)
                return {
                    "success": True,
                    "data": result.get("data"),
                    "error": None,
                    "run_id": run_id,
                    "step_results": [
                        {
                            "step_id": sr.get("stepId"),
                            "success": sr.get("success", False),
                            "error": sr.get("error"),
                        }
                        for sr in step_results
                    ],
                    "tool_id": tool_id,
                }

            # Async accepted — run started but not yet complete. Poll for result.
            if status == "running" and run_id:
                logger.info("superglue tool %s running async, polling run_id=%s", tool_id, run_id)
                polled_result = await _poll_run_status(
                    run_id, tool_id=tool_id, tenant_id=tenant_id
                )
                if polled_result.get("success") is True:
                    _delete_superglue_call_row(_call_id, tenant_id)
                elif not polled_result.get("outcome_ambiguous", False):
                    _mark_superglue_call_failed(
                        _call_id,
                        str(polled_result.get("error") or "Superglue run failed")[:200],
                        tenant_id,
                    )
                return polled_result

            # Failed or unknown — retain a terminal failure record for audit.
            failure_message = result.get("error") or f"Superglue returned status: {status}"
            if _call_persisted:
                _mark_superglue_call_failed(_call_id, str(failure_message)[:200], tenant_id)
            return {
                "success": False,
                "data": result.get("data"),
                "error": failure_message,
                "run_id": run_id,
                "step_results": [
                    {
                        "step_id": sr.get("stepId"),
                        "success": sr.get("success", False),
                        "error": sr.get("error"),
                    }
                for sr in step_results
                ],
                "tool_id": tool_id,
            }

        # ── FAILURE: mark in DB for audit (don't delete — keep for recovery) ──
        if _call_persisted:
            _mark_superglue_call_failed(
                _call_id,
                f"HTTP {res.status_code}",
                tenant_id,
                status="ambiguous" if res.status_code >= 500 else "failed",
            )
        return {
            "success": False,
            "error": f"Superglue returned HTTP {res.status_code}",
            "tool_id": tool_id,
            "outcome_ambiguous": res.status_code >= 500,
        }

    except Exception as exc:
        logger.error("superglue_execute_tool error: %s", str(exc)[:200])
        # A dropped connection can happen after Superglue accepted a write.
        # Never mark a non-read operation as safely retryable in that case.
        outcome_ambiguous = not _can_safely_recover_tool_call(safety_level)
        error_message = (
            "Superglue operation outcome is unknown; manual reconciliation is required."
            if outcome_ambiguous else str(exc)[:200]
        )
        if _call_persisted:
            _mark_superglue_call_failed(
                _call_id,
                error_message,
                tenant_id,
                status="ambiguous" if outcome_ambiguous else "failed",
            )
        return {
            "success": False,
            "error": error_message,
            "tool_id": tool_id,
            "outcome_ambiguous": outcome_ambiguous,
        }


# ── DB queue helpers for Superglue calls (small + surgical) ────────────

def _delete_superglue_call_row(call_id: str, tenant_id: Optional[str] = None) -> None:
    """Delete a completed Superglue call from the queue."""
    try:
        from database.base import SessionLocal
        from database.models.core import SuperglueCallQueue
        from sqlalchemy import text
        _db = SessionLocal()
        try:
            if tenant_id and _db.bind and _db.bind.dialect.name == "postgresql":
                _db.execute(text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"), {"tenant_id": tenant_id})
            query = _db.query(SuperglueCallQueue).filter(SuperglueCallQueue.id == call_id)
            if tenant_id:
                query = query.filter(SuperglueCallQueue.company_id == tenant_id)
            query.delete()
            _db.commit()
        finally:
            _db.close()
    except Exception as exc:
        logger.warning("superglue_call_delete_failed: %s", str(exc)[:200])


def _can_safely_recover_tool_call(safety_level: Optional[str]) -> bool:
    """Only retry operations whose replay cannot create external side effects."""
    return safety_level in {"read", "sensitive_pii"}


def _sync_ticket_tool_execution_status(
    db,
    company_id: Optional[str],
    idempotency_key: Optional[str],
    status: str,
    error: Optional[str] = None,
) -> None:
    """Reconcile the outer idempotency record when a durable call is recovered."""
    if not company_id or not idempotency_key:
        return
    from sqlalchemy import text

    if getattr(db, "bind", None) and db.bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
            {"tenant_id": str(company_id)},
        )
    db.execute(
        text(
            "UPDATE ticket_tool_executions "
            "SET status = :status, error_message = :error_message, "
            "executed_at = CASE WHEN :status = 'completed' THEN CURRENT_TIMESTAMP ELSE NULL END "
            "WHERE idempotency_key = :idempotency_key AND company_id = :company_id"
        ),
        {
            "status": status,
            "error_message": str(error or "")[:1000] or None,
            "idempotency_key": idempotency_key,
            "company_id": str(company_id),
        },
    )


def _mark_superglue_call_failed(
    call_id: str,
    error: str,
    tenant_id: Optional[str] = None,
    status: str = "failed",
) -> None:
    """Persist a terminal failed/ambiguous Superglue call outcome."""
    if status not in {"failed", "ambiguous"}:
        raise ValueError("Superglue call terminal status must be failed or ambiguous")
    try:
        from database.base import SessionLocal
        from database.models.core import SuperglueCallQueue
        from datetime import datetime, timezone
        from sqlalchemy import text
        _db = SessionLocal()
        try:
            if tenant_id and _db.bind and _db.bind.dialect.name == "postgresql":
                _db.execute(text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"), {"tenant_id": tenant_id})
            query = _db.query(SuperglueCallQueue).filter(SuperglueCallQueue.id == call_id)
            if tenant_id:
                query = query.filter(SuperglueCallQueue.company_id == tenant_id)
            row = query.first()
            if row:
                row.status = status
                row.error_message = error[:500]
                row.completed_at = datetime.now(timezone.utc)
                _db.commit()
        finally:
            _db.close()
    except Exception as exc:
        logger.warning("superglue_call_mark_failed_error: %s", str(exc)[:200])


# Track if we've already warned about the missing table (avoid log spam)
_superglue_queue_table_missing_warned = False

async def recover_stuck_superglue_calls() -> None:
    """Recovery worker: retry stuck Superglue calls after Render restart.

    Called by background loop in main.py (same as LLM recovery worker).
    Finds calls with status='in_progress' (Render died mid-call) and
    retries them.

    The queue is provisioned by Alembic. If an older deployment has not
    applied the migration yet, this function silently skips — no log spam.
    """
    global _superglue_queue_table_missing_warned
    try:
        from database.base import SessionLocal
        from database.models.core import SuperglueCallQueue
        import json as _json
        from datetime import datetime, timedelta, timezone
        from sqlalchemy import and_, or_, text as _sql_text

        from app.core.tenant_context import tenant_bypass
        with tenant_bypass(reason="Superglue queue recovery worker"):
            _db = SessionLocal()
            try:
                # Check if table exists first (avoid spamming errors every 60s)
                try:
                    _db.execute(_sql_text("SELECT 1 FROM superglue_call_queue LIMIT 1"))
                except Exception as table_check_exc:
                    if "does not exist" in str(table_check_exc).lower():
                        if not _superglue_queue_table_missing_warned:
                            logger.info(
                                "superglue_call_recovery: table superglue_call_queue not yet created — "
                                "will be auto-created on first Superglue DB-backed call. Skipping recovery loop."
                            )
                            _superglue_queue_table_missing_warned = True
                        return  # Table doesn't exist yet — silent skip
                    raise  # Different error — re-raise

                # Never replay a call that may still be executing in a live API
                # worker. The normal HTTP + async-poll path completes within 3
                # minutes; a 5-minute lease marks genuinely abandoned calls.
                stale_before = datetime.now(timezone.utc) - timedelta(minutes=5)
                recovery_query = _db.query(SuperglueCallQueue).filter(
                    SuperglueCallQueue.status.in_(["in_progress", "recovering"]),
                    or_(
                        SuperglueCallQueue.updated_at < stale_before,
                        and_(
                            SuperglueCallQueue.updated_at.is_(None),
                            SuperglueCallQueue.created_at < stale_before,
                        ),
                    ),
                ).order_by(SuperglueCallQueue.created_at.asc()).limit(5)
                if _db.bind and _db.bind.dialect.name == "postgresql":
                    recovery_query = recovery_query.with_for_update(skip_locked=True)
                stuck_rows = recovery_query.all()

                if not stuck_rows:
                    return

                # Claim the batch before any network calls. A second worker
                # will see a fresh lease and cannot replay the same operation.
                claimed_at = datetime.now(timezone.utc)
                for row in stuck_rows:
                    row.status = "recovering"
                    row.updated_at = claimed_at
                _db.commit()

                # Table exists now — reset the warned flag
                _superglue_queue_table_missing_warned = False

                logger.info("superglue_call_recovery: found %d stale calls", len(stuck_rows))

                for row in stuck_rows:
                    retry_count = int(row.retry_count or 0)
                    max_retries = int(row.max_retries or 2)
                    if retry_count >= max_retries:
                        # Max retries exceeded — mark failed
                        if row.company_id and getattr(_db, "bind", None) and _db.bind.dialect.name == "postgresql":
                            _db.execute(
                                _sql_text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
                                {"tenant_id": str(row.company_id)},
                            )
                        row.status = "failed"
                        row.error_message = "max retries exceeded during recovery"
                        row.completed_at = datetime.now(timezone.utc)
                        _sync_ticket_tool_execution_status(
                            _db, row.company_id, row.idempotency_key, "failed",
                            row.error_message,
                        )
                        _db.commit()
                        continue

                    # A process may have died after the provider accepted a write
                    # but before PARWA recorded the result. Replaying an ambiguous
                    # write could double-refund or duplicate a CRM comment. Only
                    # read-only calls are safe to replay automatically.
                    if not _can_safely_recover_tool_call(row.safety_level):
                        row.status = "ambiguous"
                        row.error_message = (
                            "Interrupted write has an ambiguous outcome; manual reconciliation required"
                        )
                        row.completed_at = datetime.now(timezone.utc)
                        _sync_ticket_tool_execution_status(
                            _db, row.company_id, row.idempotency_key, "ambiguous",
                            row.error_message,
                        )
                        _db.commit()
                        continue

                    # Retry the call
                    try:
                        # New rows are encrypted at rest. Support legacy plaintext
                        # rows during the rolling migration, then rewrite them encrypted.
                        try:
                            from shared.utils.token_encryption import decrypt_token, encrypt_token
                            decrypted_payload = decrypt_token(row.input_data)
                            input_data = _json.loads(decrypted_payload)
                        except Exception:
                            try:
                                input_data = _json.loads(row.input_data)
                                from shared.utils.token_encryption import encrypt_token
                                row.input_data = encrypt_token(_json.dumps(input_data))
                            except Exception:
                                if row.company_id and getattr(_db, "bind", None) and _db.bind.dialect.name == "postgresql":
                                    _db.execute(
                                        _sql_text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
                                        {"tenant_id": str(row.company_id)},
                                    )
                                row.status = "failed"
                                row.error_message = "queued payload could not be decrypted"
                                row.completed_at = datetime.now(timezone.utc)
                                _sync_ticket_tool_execution_status(
                                    _db, row.company_id, row.idempotency_key, "failed",
                                    row.error_message,
                                )
                                _db.commit()
                                continue

                        # Set tenant RLS context before modifying this tenant's queue row.
                        if row.company_id and getattr(_db, "bind", None) and _db.bind.dialect.name == "postgresql":
                            _db.execute(
                                _sql_text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
                                {"tenant_id": str(row.company_id)},
                            )
                        row.retry_count = retry_count + 1
                        row.updated_at = datetime.now(timezone.utc)
                        _db.commit()

                        # Make the actual call (without re-persisting to avoid loops)
                        result = await _execute_tool_raw(
                            row.tool_id, input_data, tenant_id=row.company_id
                        )

                        if result.get("success"):
                            # Success — delete the row
                            if row.company_id and getattr(_db, "bind", None) and _db.bind.dialect.name == "postgresql":
                                _db.execute(
                                    _sql_text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
                                    {"tenant_id": str(row.company_id)},
                                )
                            _sync_ticket_tool_execution_status(
                                _db, row.company_id, row.idempotency_key, "completed"
                            )
                            _db.query(SuperglueCallQueue).filter(
                                SuperglueCallQueue.id == row.id,
                                SuperglueCallQueue.company_id == row.company_id,
                            ).delete()
                            _db.commit()
                            logger.info("superglue_call_recovery: call %s retried successfully", row.id[:8])
                        else:
                            if row.company_id and getattr(_db, "bind", None) and _db.bind.dialect.name == "postgresql":
                                _db.execute(
                                    _sql_text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
                                    {"tenant_id": str(row.company_id)},
                                )
                            row.error_message = result.get("error", "unknown")[:500]
                            if int(row.retry_count or 0) < max_retries:
                                # Read-only calls may be retried again after a fresh lease.
                                row.status = "in_progress"
                                row.updated_at = datetime.now(timezone.utc)
                            else:
                                row.status = "failed"
                                row.completed_at = datetime.now(timezone.utc)
                                _sync_ticket_tool_execution_status(
                                    _db, row.company_id, row.idempotency_key, "failed",
                                    row.error_message,
                                )
                            _db.commit()
                    except Exception as retry_exc:
                        logger.warning(
                            "superglue_call_recovery_retry_failed: call=%s err=%s",
                            row.id[:8], str(retry_exc)[:200],
                        )
            finally:
                _db.close()
    except Exception as exc:
        logger.warning("recover_stuck_superglue_calls_error: %s", str(exc)[:200])


async def _execute_tool_raw(tool_id: str, input_data: dict, tenant_id: str = None) -> dict:
    """Internal: execute tool WITHOUT DB persistence (used by recovery worker).

    The recovery worker calls this to avoid creating a new queue row
    (which would cause an infinite loop).
    """
    if not is_configured():
        return {"success": False, "error": "Superglue not configured"}
    if not tenant_id:
        return {"success": False, "error": "Tenant context is required for tool execution"}

    url, token = _get_config()
    if not token:
        return {"success": False, "error": "Superglue backend credentials are unavailable"}
    try:
        actual_tool_id = namespaced_tool_id(tool_id, tenant_id)
    except ValueError:
        return {"success": False, "error": "Tool ID belongs to a different tenant"}

    if not await verify_tool_exists(actual_tool_id, tenant_id=tenant_id):
        return {
            "success": False,
            "error": "Queued tool is unavailable or its tenant integration is not connected; retry was not executed",
        }

    try:
        payload = {"inputs": input_data}
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            **_session_headers(),
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            res = await client.post(
                f"{_get_core_url()}/{actual_tool_id}/run",
                headers=headers,
                json=payload,
            )
            if res.status_code == 404:
                cfg_res = await client.get(
                    f"{_get_core_url()}/{actual_tool_id}", headers=headers
                )
                if cfg_res.status_code == 200:
                    tool_cfg = cfg_res.json()
                    if isinstance(tool_cfg, dict) and "data" in tool_cfg:
                        tool_cfg = tool_cfg["data"]
                    res = await client.post(
                        f"{_get_core_url()}/run",
                        headers=headers,
                        json={"tool": tool_cfg, "payload": input_data},
                    )

        if res.status_code in (200, 202):
            result = res.json()
            if str(result.get("status", "")).lower() == "success":
                return {
                    "success": True,
                    "data": result.get("data"),
                    "error": None,
                }
            return {
                "success": False,
                "error": result.get("error", "unknown"),
            }
        return {"success": False, "error": f"HTTP {res.status_code}"}
    except Exception as exc:
        return {"success": False, "error": str(exc)[:200]}


async def _poll_run_status(run_id: str, tool_id: str = "", tenant_id: Optional[str] = None, max_polls: int = 30, interval: float = 2.0) -> Dict[str, Any]:
    """Poll a Superglue run until it completes (success/failed) or times out.

    Used for async-execution tools that return status=running.
    Returns the same shape as execute_tool():
        {success, data, error, run_id, step_results, tool_id}
    """
    url, admin_token = _get_config()
    # The run_id is returned by the immediately preceding authenticated
    # execution and is never supplied by a user. Use the backend API key to
    # retrieve only that run's completion result.
    if not url or not admin_token:
        return {
            "success": False,
            "error": "Superglue run status is unavailable",
            "run_id": run_id,
            "tool_id": tool_id,
            "outcome_ambiguous": True,
        }
    token = admin_token

    import asyncio

    for poll_idx in range(max_polls):
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
                res = await client.get(
                    f"{url}/v1/runs/{run_id}",
                    headers={"Authorization": f"Bearer {token}", **_session_headers()},
                )

            if res.status_code != 200:
                logger.warning("superglue poll %d/%d status=%d", poll_idx + 1, max_polls, res.status_code)
                await asyncio.sleep(interval)
                continue

            result = res.json()
            status = str(result.get("status", "unknown")).lower()
            step_results = result.get("stepResults", []) or []

            if status == "success":
                return {
                    "success": True,
                    "data": result.get("data"),
                    "error": None,
                    "run_id": run_id,
                    "step_results": [
                        {"step_id": sr.get("stepId"), "success": sr.get("success", False), "error": sr.get("error")}
                        for sr in step_results
                    ],
                    "tool_id": tool_id,
                }

            if status in {"failed", "aborted"}:
                return {
                    "success": False,
                    "data": result.get("data"),
                    "error": result.get("error") or (
                        "Tool execution was aborted" if status == "aborted" else "Tool execution failed"
                    ),
                    "run_id": run_id,
                    "step_results": [
                        {"step_id": sr.get("stepId"), "success": sr.get("success", False), "error": sr.get("error")}
                        for sr in step_results
                    ],
                    "tool_id": tool_id,
                }

            # Still running — wait and retry
            logger.info("superglue poll %d/%d status=%s, waiting %.1fs", poll_idx + 1, max_polls, status, interval)
            await asyncio.sleep(interval)

        except Exception as exc:
            logger.warning("superglue poll %d/%d error: %s", poll_idx + 1, max_polls, str(exc)[:100])
            await asyncio.sleep(interval)

    # Timed out
    return {
        "success": False,
        "error": f"Superglue run {run_id} did not complete within {max_polls * interval:.0f}s",
        "run_id": run_id,
        "tool_id": tool_id,
        "outcome_ambiguous": True,
    }


# Backwards-compat alias
_get_run_status = _poll_run_status


async def get_available_tools_description(tenant_id: Optional[str] = None) -> str:
    """Get a human-readable description of available tools for the LLM.

    This is what PARWA's LLM sees to decide which tool to call.
    Includes: tool ID, name, instruction (what it does), required inputs.
    Skips archived tools.

    2026-09 tenant isolation: when tenant_id is provided, ONLY that
    tenant's tools ("tenant_{tenant_id}__*" ids) are shown — previously
    every tenant's LLM could see and pick ANOTHER tenant's raw tool ids
    (cross-tenant leak + guaranteed 404 on execute).
    """
    tools = await list_tools(tenant_id)
    if not tools:
        return "No Superglue tools available."

    lines = []
    for tool in tools:
        if tool.get("archived", False):
            continue  # hide archived tools from LLM

        tool_id = tool.get("id", "?")
        name = tool.get("name", "?")
        instruction = tool.get("instruction", "") or ""
        schema = tool.get("inputSchema", {}) or {}
        properties = schema.get("properties", {}) if schema else {}
        required = schema.get("required", []) if schema else []

        if properties:
            param_parts = []
            for k, v in properties.items():
                ptype = v.get("type", "string")
                desc = v.get("description", "")
                req_marker = " (required)" if k in required else " (optional)"
                if desc:
                    param_parts.append(f"{k}: {ptype}{req_marker} — {desc}")
                else:
                    param_parts.append(f"{k}: {ptype}{req_marker}")
            params = "\n      ".join(param_parts)
        else:
            params = "no params"

        # Include instruction so LLM understands what the tool DOES (not just its name)
        if instruction:
            lines.append(f"- {tool_id} — {name}\n    what it does: {instruction}\n    inputs:\n      {params}")
        else:
            lines.append(f"- {tool_id} — {name}\n    inputs:\n      {params}")

    return "Available Superglue tools (each is a multi-step workflow — pick ONE that matches the customer's intent):\n" + "\n".join(lines)


# ── OSS system management ────────────────────────────────────────────
# The archived OSS API stores credentials on System records. It does not
# expose /v1/connections or /v1/service-accounts. Each PARWA tenant/provider
# receives a unique system ID; the backend-only API key never reaches clients.

def namespaced_system_id(system_id: str, tenant_id: str) -> str:
    """Return a deterministic Superglue system ID owned by one PARWA tenant."""
    if not tenant_id:
        raise ValueError("Tenant context is required for Superglue systems")
    prefix = f"tenant_{tenant_id}__"
    if system_id.startswith("tenant_") and "__" in system_id:
        if not system_id.startswith(prefix):
            raise ValueError("Superglue system belongs to a different tenant")
        return system_id
    return f"{prefix}{system_id}"


def _system_headers() -> Dict[str, str]:
    url, token = _get_config()
    if not url or not token:
        raise RuntimeError("Superglue backend credentials are not configured")
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        **_session_headers(),
    }


def _safe_system_metadata(value: Any) -> Dict[str, Any]:
    """Remove secret-like values even if a caller put them in metadata."""
    if not isinstance(value, dict):
        return {}
    sensitive_fragments = ("secret", "token", "password", "credential", "api_key", "apikey")
    safe: Dict[str, Any] = {}
    for key, item in value.items():
        key_text = str(key).lower()
        if any(fragment in key_text for fragment in sensitive_fragments):
            continue
        if isinstance(item, dict):
            safe[key] = _safe_system_metadata(item)
        elif isinstance(item, list):
            safe[key] = [
                _safe_system_metadata(entry) if isinstance(entry, dict) else entry
                for entry in item
            ]
        else:
            safe[key] = item
    return safe


def _safe_system_data(record: Dict[str, Any], system_id: str) -> Dict[str, Any]:
    """Project a system record without ever returning stored credentials."""
    safe_keys = (
        "name", "url", "icon", "specificInstructions",
        "createdAt", "updatedAt", "created_at", "updated_at", "environment",
    )
    safe = {key: record[key] for key in safe_keys if key in record}
    safe["metadata"] = _safe_system_metadata(record.get("metadata"))
    safe["id"] = system_id
    safe["systemId"] = system_id
    safe["credentials"] = {}
    return safe


async def _fetch_system_record(system_id: str, tenant_id: str) -> Dict[str, Any]:
    """Fetch the private OSS System record. Never expose raw credentials to clients."""
    url, _ = _get_config()
    remote_id = namespaced_system_id(system_id, tenant_id)
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(
            f"{url}/v1/systems/{quote(remote_id, safe='')}",
            headers=_system_headers(),
            params={"env": "prod"},
        )
    if response.status_code == 404:
        return {"success": False, "error": "System not found"}
    if response.status_code != 200:
        return {"success": False, "error": f"Superglue system read failed (HTTP {response.status_code})"}
    payload = response.json()
    data = payload.get("data", payload) if isinstance(payload, dict) else {}
    if isinstance(data, dict) and isinstance(data.get("system"), dict):
        data = data["system"]
    if not isinstance(data, dict) or data.get("id") != remote_id:
        return {"success": False, "error": "Superglue returned an unexpected system record"}
    return {"success": True, "record": data}


async def create_system(
    system_id: str, name: str, url: str, tenant_id: Optional[str] = None,
    credentials: Optional[Dict[str, Any]] = None, metadata: Optional[Dict[str, Any]] = None,
    icon: str = "", specific_instructions: str = "",
    customer_api_key: Optional[str] = None, credential_url: Optional[str] = None,
    template_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Create/update a tenant-owned System record using the OSS /v1/systems API."""
    if not is_configured():
        return {"success": False, "error": "Superglue not configured"}
    if not tenant_id:
        return {"success": False, "error": "Tenant context is required"}
    try:
        remote_id = namespaced_system_id(system_id, tenant_id)
        cfg_url, _ = _get_config()
        system_metadata = dict(metadata or {})
        system_metadata.update({"parwa_tenant_id": str(tenant_id), "parwa_system_id": system_id})
        remote_credentials = dict(credentials or {})
        if str(system_metadata.get("auth_type", "")).lower() == "basic_auth":
            username = str(remote_credentials.get("username") or "")
            password = str(remote_credentials.get("password") or "")
            if username and password:
                import base64
                encoded = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
                remote_credentials["basic_auth"] = f"Basic {encoded}"

        body = {
            "id": remote_id,
            "name": name,
            "url": credential_url or url,
            "credentials": remote_credentials,
            "specificInstructions": specific_instructions or "",
            "icon": icon or "",
            "metadata": system_metadata,
            "environment": "prod",
            "multiTenancyMode": "disabled",
            "templateName": template_id or "",
        }
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            existing = await client.get(
                f"{cfg_url}/v1/systems/{quote(remote_id, safe='')}",
                headers=_system_headers(),
                params={"env": "prod"},
            )
            if existing.status_code == 200:
                response = await client.patch(
                    f"{cfg_url}/v1/systems/{quote(remote_id, safe='')}?env=prod",
                    headers=_system_headers(),
                    json={key: value for key, value in body.items() if key != "id"},
                )
            elif existing.status_code == 404:
                response = await client.post(
                    f"{cfg_url}/v1/systems", headers=_system_headers(), json=body,
                )
            else:
                return {"success": False, "error": f"Could not inspect existing Superglue system (HTTP {existing.status_code})"}
        if response.status_code not in (200, 201):
            logger.error("superglue_system_write_failed tenant=%s system=%s status=%s", str(tenant_id)[:12], system_id[:80], response.status_code)
            return {"success": False, "error": f"Could not save tenant system (HTTP {response.status_code})"}
        payload = response.json()
        data = payload.get("data", payload) if isinstance(payload, dict) else {}
        if isinstance(data, dict) and isinstance(data.get("system"), dict):
            data = data["system"]
        if not isinstance(data, dict):
            return {"success": False, "error": "Superglue returned an invalid system response"}
        return {"success": True, "data": _safe_system_data(data, system_id)}
    except Exception as exc:
        logger.warning("superglue_create_system_error: %s", str(exc)[:160])
        return {"success": False, "error": "Could not save tenant system"}


async def get_system(system_id: str, tenant_id: Optional[str] = None) -> Dict[str, Any]:
    """Read exactly this tenant’s namespaced System without exposing credentials."""
    if not is_configured():
        return {"success": False, "error": "Superglue not configured"}
    if not tenant_id:
        return {"success": False, "error": "Tenant context is required"}
    try:
        result = await _fetch_system_record(system_id, tenant_id)
        if not result.get("success"):
            return {"success": False, "error": result.get("error", "System not found")}
        return {"success": True, "data": _safe_system_data(result["record"], system_id)}
    except Exception as exc:
        logger.warning("superglue_get_system_error: %s", str(exc)[:160])
        return {"success": False, "error": "Could not read tenant system"}


async def delete_system(system_id: str, tenant_id: Optional[str] = None) -> Dict[str, Any]:
    """Delete only this tenant’s namespaced system record."""
    return await delete_tenant_credentials(system_id, str(tenant_id or ""))


async def list_tenant_systems(tenant_id: str) -> List[Dict[str, Any]]:
    """List and sanitize only the systems owned by one PARWA tenant."""
    if not is_configured() or not tenant_id:
        return []
    url, _ = _get_config()
    prefix = f"tenant_{tenant_id}__"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                f"{url}/v1/systems", headers=_system_headers(),
                params={"limit": "1000", "mode": "prod"},
            )
        if response.status_code != 200:
            logger.warning("superglue_list_systems_failed status=%s", response.status_code)
            return []
        payload = response.json()
        data = payload.get("data", payload) if isinstance(payload, dict) else []
        if isinstance(data, dict):
            data = data.get("items", [])
        if not isinstance(data, list):
            return []
        return [
            _safe_system_data(item, str(item["id"])[len(prefix):])
            for item in data
            if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].startswith(prefix)
        ]
    except Exception as exc:
        logger.warning("superglue_list_tenant_systems_error: %s", str(exc)[:160])
        return []


async def verify_custom_provider_via_superglue(
    system_id: str,
    tenant_id: str,
    test_url: str,
    auth_type: str,
    credentials: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Verify a customer-defined provider using a temporary saved Superglue tool.

    Secrets are referenced from the tenant-namespaced Superglue System record.
    PARWA never sends the provider request directly from this verification path.
    """
    if not is_configured():
        return {"success": False, "error": "Superglue is not configured"}
    if not tenant_id:
        return {"success": False, "error": "Tenant context is required"}

    try:
        from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
        import re
        import asyncio

        remote_id = namespaced_system_id(system_id, tenant_id)
        credential_values = credentials if isinstance(credentials, dict) else {}
        normalized_auth = str(auth_type or "").strip().lower()
        secret_key = next(
            (
                key for key in ("access_token", "api_key", "token", "api_token")
                if isinstance(credential_values.get(key), str) and credential_values.get(key)
            ),
            None,
        )
        headers: Dict[str, str] = {"Accept": "application/json"}
        target_url = str(test_url or "").strip()

        if normalized_auth in {"bearer", "api_key"}:
            if not secret_key:
                return {"success": False, "error": "A provider API key or token is required"}
            headers["Authorization"] = f"Bearer <<{remote_id}_{secret_key}>>"
        elif normalized_auth == "api_key_header":
            if not secret_key:
                return {"success": False, "error": "A provider API key is required"}
            header_name = str(credential_values.get("header_name") or "X-API-Key").strip()
            if not re.fullmatch(r"[A-Za-z0-9-]{1,100}", header_name):
                return {"success": False, "error": "The custom authentication header name is invalid"}
            headers[header_name] = f"<<{remote_id}_{secret_key}>>"
        elif normalized_auth == "api_key_query":
            if not secret_key:
                return {"success": False, "error": "A provider API key is required"}
            parameter = str(credential_values.get("param_name") or "api_key").strip()
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", parameter):
                return {"success": False, "error": "The API key query parameter is invalid"}
            parsed = urlsplit(target_url)
            remaining = [
                (key, value)
                for key, value in parse_qsl(parsed.query, keep_blank_values=True)
                if key != parameter
            ]
            query = urlencode(remaining)
            reference = f"<<{remote_id}_{secret_key}>>"
            query = f"{query}&" if query else ""
            query += f"{quote(parameter, safe='')}={reference}"
            target_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, query, ""))
        elif normalized_auth == "basic_auth":
            if not credential_values.get("username") or not credential_values.get("password"):
                return {"success": False, "error": "Basic authentication requires a username and password"}
            headers["Authorization"] = f"<<{remote_id}_basic_auth>>"
        else:
            return {"success": False, "error": "This custom authentication method is not supported by the Superglue verifier"}

        parsed_target = urlsplit(target_url)
        if (
            parsed_target.scheme.lower() != "https"
            or not parsed_target.hostname
            or parsed_target.username
            or parsed_target.password
            or parsed_target.fragment
        ):
            return {"success": False, "error": "The provider test URL must be a public HTTPS URL"}

        base_url, _ = _get_config()
        tool_id = namespaced_system_id(f"parwa-provider-check-{uuid.uuid4().hex}", tenant_id)
        tool_path = f"{base_url}/v1/tools/{quote(tool_id, safe='')}"
        tool = {
            "id": tool_id,
            "name": "PARWA provider credential check",
            "instruction": "Perform one read-only GET request to verify provider authentication. Do not change remote data.",
            "inputSchema": {"type": "object", "properties": {}, "required": []},
            "steps": [{
                "id": "verify_provider",
                "instruction": "Call the provider's configured read-only authentication endpoint.",
                "config": {
                    "type": "request",
                    "systemId": remote_id,
                    "method": "GET",
                    "url": target_url,
                    "headers": headers,
                    # Superglue only returns stepResults[].http when captureHttpResponse is enabled.
                    "captureHttpResponse": True,
                },
            }],
            # Return the HTTP status from the step envelope as the tool's public
            # result too. Some deployed Superglue runtimes omit stepResults.http
            # from the REST response even when captureHttpResponse is enabled.
            "outputTransform": (
                "(sourceData) => { "
                "const step = sourceData.verify_provider || {}; "
                "const http = step.http || {}; "
                "return { statusCode: http.statusCode ?? null, stepSuccess: step.success === true }; "
                "}"
            ),
        }

        result: Dict[str, Any] = {"success": False, "status_code": None}
        tool_created = False
        cleanup_failed = False
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
            try:
                create_response = await client.post(
                    f"{base_url}/v1/tools",
                    headers=_system_headers(),
                    json=tool,
                )
                if create_response.status_code not in (200, 201):
                    result["error"] = f"Superglue could not create the temporary provider check (HTTP {create_response.status_code})"
                    return result
                tool_created = True

                run_response = await client.post(
                    f"{tool_path}/run",
                    headers=_system_headers(),
                    # Superglue interprets timeout in milliseconds; 30 caused an immediate 30ms timeout.
                    # includeStepResultData is a top-level RunRequest field, not an options field.
                    # Without it, Superglue omits stepResults[].http from the synchronous result.
                    json={"inputs": {}, "includeStepResultData": True, "options": {"async": False, "timeout": 30000}},
                )
                if run_response.status_code not in (200, 202):
                    result["error"] = f"Superglue provider check could not run (HTTP {run_response.status_code})"
                    return result
                initial_payload = run_response.json()
                payload = initial_payload
                run_status = str(payload.get("status") or "").lower()
                run_id = payload.get("runId") or payload.get("run_id")
                for _ in range(30):
                    if run_status not in {"running", "queued", "pending"}:
                        break
                    if not run_id:
                        break
                    await asyncio.sleep(2)
                    poll_response = await client.get(
                        f"{base_url}/v1/runs/{quote(str(run_id), safe='')}",
                        headers=_system_headers(),
                    )
                    if poll_response.status_code != 200:
                        break
                    payload = poll_response.json()
                    run_status = str(payload.get("status") or "").lower()

                def _step_rows(run_payload: Dict[str, Any]) -> list[dict[str, Any]]:
                    rows = run_payload.get("stepResults")
                    if not isinstance(rows, list):
                        rows = run_payload.get("step_results")
                    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []

                def _provider_step(rows: list[dict[str, Any]]) -> Dict[str, Any]:
                    return next(
                        (row for row in rows if row.get("stepId") == "verify_provider"),
                        {},
                    )

                def _coerce_http_status(value: Any) -> Optional[int]:
                    try:
                        status = int(value) if value is not None else None
                    except (TypeError, ValueError):
                        return None
                    return status if status is not None and 100 <= status <= 599 else None

                def _step_http_status(step_result: Dict[str, Any]) -> Optional[int]:
                    http_metadata = step_result.get("http")
                    if not isinstance(http_metadata, dict):
                        return None
                    return _coerce_http_status(http_metadata.get("statusCode"))

                # GET /runs/{id} returns a stored run record, which intentionally
                # omits step data. Prefer the latest step with a valid HTTP status;
                # otherwise retain the initial step's success/error metadata.
                initial_step = _provider_step(_step_rows(initial_payload))
                final_step = _provider_step(_step_rows(payload))
                step = final_step if _step_http_status(final_step) is not None else initial_step
                result_storage_uri = payload.get("resultStorageUri") or initial_payload.get("resultStorageUri")
                stored_run_data: Dict[str, Any] = {}
                results_lookup_status: Optional[int] = None
                # Try the results endpoint even when resultStorageUri is omitted.
                # Some Superglue deployments expose the run result by ID while
                # omitting the URI from the synchronous run envelope.
                if _step_http_status(step) is None and run_id:
                    results_response = await client.get(
                        f"{base_url}/v1/runs/{quote(str(run_id), safe='')}/results",
                        headers=_system_headers(),
                    )
                    results_lookup_status = results_response.status_code
                    if results_response.status_code == 200:
                        stored_results = results_response.json()
                        if isinstance(stored_results, dict):
                            nested_data = stored_results.get("data")
                            if isinstance(nested_data, dict):
                                stored_run_data = nested_data
                                if not isinstance(stored_results.get("stepResults"), list):
                                    stored_results = nested_data
                            stored_step = _provider_step(_step_rows(stored_results))
                            if stored_step:
                                step = {**step, **stored_step}

                # Prefer explicit step metadata. The output transform is a
                # compatibility path for deployed runtimes that omit http from
                # stepResults but still return the transformed run data.
                run_data = payload.get("data")
                if not isinstance(run_data, dict):
                    run_data = initial_payload.get("data")
                if not isinstance(run_data, dict):
                    run_data = stored_run_data

                http_metadata = step.get("http") if isinstance(step.get("http"), dict) else {}
                run_http_metadata = run_data.get("http") if isinstance(run_data.get("http"), dict) else {}
                status_value = (
                    http_metadata.get("statusCode")
                    if http_metadata.get("statusCode") is not None
                    else run_http_metadata.get("statusCode", run_data.get("statusCode"))
                )
                status_code = _coerce_http_status(status_value)

                step_success = step.get("success") if step else None
                if step_success is None and isinstance(run_data.get("stepSuccess"), bool):
                    step_success = run_data["stepSuccess"]
                # Never mark a provider verified without explicit 2xx evidence.
                # A successful tool run alone is insufficient when the runtime
                # omits the request step's HTTP response metadata.
                http_status_valid = status_code is not None and 200 <= status_code < 300
                # Successful Superglue request-step execution is the 2xx signal
                # when this OSS runtime omits optional numeric HTTP metadata.
                inferred_http_success = status_code is None and step_success is True
                success = (
                    run_status in {"success", "completed"}
                    and step_success is True
                    and (http_status_valid or inferred_http_success)
                )
                failure_detail = ""
                for candidate in (
                    step.get("error") if isinstance(step, dict) else None,
                    step.get("message") if isinstance(step, dict) else None,
                    payload.get("error"),
                    payload.get("message"),
                ):
                    if isinstance(candidate, str) and candidate.strip():
                        failure_detail = candidate.strip()
                        break
                # Diagnostics must never echo credentials or Authorization headers.
                failure_detail = re.sub(
                    r"(?i)(authorization|api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*[^,\s}]+",
                    r"\1=[REDACTED]",
                    failure_detail,
                )
                failure_detail = re.sub(r"(?i)Bearer\s+[^,\s}]+", "Bearer [REDACTED]", failure_detail)
                result_storage_available = bool(result_storage_uri)
                if results_lookup_status is not None:
                    result_storage_available = results_lookup_status == 200
                diagnostic = (
                    f"status={run_status or 'unknown'}, "
                    f"http_status={status_code if status_code is not None else 'unknown'}, "
                    f"step_success={step_success}, "
                    f"run_http_status={run_response.status_code}, "
                    f"step_result_fields={','.join(sorted(step.keys())) if isinstance(step, dict) else 'none'}, "
                    f"result_storage_available={result_storage_available}, "
                    f"results_lookup_status={results_lookup_status if results_lookup_status is not None else 'not_attempted'}, "
                    f"run_payload_fields={','.join(sorted(payload.keys()))}"
                )
                if failure_detail:
                    diagnostic += f", detail={failure_detail[:140]}"
                result.update({
                    "success": success,
                    "status_code": status_code,
                    "evidence_source": "superglue-step-success" if inferred_http_success and success else ("http-status" if status_code is not None else None),
                    "result_storage_available": result_storage_available,
                    "message": (
                        "Provider authentication verified through Superglue"
                        if success
                        else (
                            "Superglue completed the run but did not expose HTTP response evidence. "
                            "Enable Store run results in Superglue Settings → Organization if available, "
                            "or upgrade the runtime to return step HTTP metadata, then retry verification."
                            if run_status in {"success", "completed"}
                            and step_success is True
                            and status_code is None
                            and results_lookup_status == 404
                            else f"Superglue provider check did not succeed ({diagnostic})"
                        )
                    ),
                })
            except Exception as exc:
                logger.warning("superglue_provider_verification_failed error_type=%s", type(exc).__name__)
                result["error"] = "Superglue could not complete the provider verification request"
            finally:
                if tool_created:
                    try:
                        delete_response = await client.delete(
                            tool_path,
                            headers=_system_headers(),
                        )
                        if delete_response.status_code not in (200, 204, 404):
                            cleanup_failed = True
                            if delete_response.status_code == 400:
                                # Some Superglue OSS gateways reject DELETE for saved tools.
                                # Fall back to archive and confirm the tool is no longer active.
                                archive_response = await client.put(
                                    tool_path,
                                    headers=_system_headers(),
                                    json={"archived": True},
                                )
                                if archive_response.status_code == 200:
                                    list_response = await client.get(
                                        f"{base_url}/v1/tools",
                                        headers=_system_headers(),
                                    )
                                    if list_response.status_code == 200:
                                        listed_payload = list_response.json()
                                        active_rows = listed_payload.get("data", listed_payload)
                                        if isinstance(active_rows, dict):
                                            active_rows = active_rows.get("items", active_rows.get("tools", []))
                                        cleanup_failed = (
                                            not isinstance(active_rows, list)
                                            or any(
                                                isinstance(item, dict) and item.get("id") == tool_id
                                                for item in active_rows
                                            )
                                        )
                    except Exception:
                        cleanup_failed = True

        if cleanup_failed:
            logger.warning("superglue_provider_check_cleanup_failed")
            result["success"] = False
            result["error"] = "Superglue could not remove the temporary provider verification tool"
        return result
    except ValueError as exc:
        return {"success": False, "error": str(exc)[:180]}
    except Exception as exc:
        logger.warning("superglue_provider_verification_failed error_type=%s", type(exc).__name__)
        return {"success": False, "error": "Superglue could not complete the provider verification request"}


# ── Superglue Catalog Discovery (for Custom integrations/databases) ─────
# When a user wants to connect a platform NOT in our curated catalog,
# we ask Superglue "what auth does this platform need?" and get back
# the auth type + required fields. This is the "Ask Superglue" flow.

async def discover_auth_schema(
    platform_name: str,
    platform_type: str = "integration",
    tenant_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Return a safe generic form; the archived OSS REST API has no auth-schema route."""
    if platform_type == "database":
        return {
            "success": True,
            "auth_type": "database",
            "fields": [
                {"key": "host", "label": "Host", "type": "text", "required": True},
                {"key": "port", "label": "Port", "type": "text", "required": True},
                {"key": "database", "label": "Database", "type": "text", "required": True},
                {"key": "username", "label": "Username", "type": "text", "required": True},
                {"key": "password", "label": "Password", "type": "password", "required": True},
            ],
            "url_hint": "",
            "discovery_source": "parwa_fallback",
        }
    return {
        "success": True,
        "auth_type": "api_key",
        "fields": [
            {"key": "base_url", "label": "API Base URL", "type": "text", "required": True},
            {"key": "api_key", "label": "API Key / Token", "type": "password", "required": True},
        ],
        "url_hint": "",
        "discovery_source": "parwa_fallback",
    }


async def delete_tenant_credentials(system_id: str, tenant_id: str) -> Dict[str, Any]:
    """Delete only this tenant’s namespaced OSS System record."""
    if not is_configured():
        return {"success": False, "error": "Superglue not configured"}
    if not tenant_id:
        return {"success": False, "error": "Tenant context is required"}
    url, _ = _get_config()
    remote_id = namespaced_system_id(system_id, tenant_id)
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            # This DELETE has no request body. Sending Content-Type: application/json
            # without a body is rejected by the deployed Superglue gateway (HTTP 400).
            headers = _system_headers()
            headers.pop("Content-Type", None)
            response = await client.delete(
                f"{url}/v1/systems/{quote(remote_id, safe='')}?env=prod",
                headers=headers,
            )
        if response.status_code in (200, 204, 404):
            return {"success": True}
        # Keep the upstream reason useful for diagnosis without exposing credentials.
        safe_detail = ""
        try:
            payload = response.json()
            if isinstance(payload, dict):
                detail = payload.get("detail") or payload.get("message") or payload.get("error")
                if isinstance(detail, dict):
                    detail = detail.get("message") or detail.get("error") or detail.get("code")
                if isinstance(detail, str):
                    import re
                    safe_detail = re.sub(
                        r"(?i)(authorization|api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*[^,\s}]+",
                        r"\1=[REDACTED]",
                        detail,
                    )
                    safe_detail = re.sub(r"(?i)Bearer\s+[^,\s}]+", "Bearer [REDACTED]", safe_detail)
                    safe_detail = safe_detail[:180]
        except Exception:
            safe_detail = ""
        suffix = f": {safe_detail}" if safe_detail else ""
        return {"success": False, "error": f"Could not delete tenant system (HTTP {response.status_code}){suffix}"}
    except Exception as exc:
        logger.warning("superglue_system_delete_error: %s", str(exc)[:160])
        return {"success": False, "error": "Could not delete tenant system"}


async def start_oauth_exchange(
    system_id: str,
    tenant_id: str,
    oauth_app_id: Optional[str] = None,
) -> Dict[str, Any]:
    """The archived OSS REST API has no managed OAuth exchange endpoints."""
    return {
        "success": False,
        "unsupported": True,
        "error": (
            "Managed OAuth is not available in this Superglue OSS API version. "
            "Use a provider API token or implement a PARWA-owned OAuth callback for this provider."
        ),
    }


async def check_oauth_credentials(system_id: str, tenant_id: str) -> Dict[str, Any]:
    """Fail closed because managed OAuth status is absent from this OSS API."""
    return {
        "success": False,
        "connected": False,
        "unsupported": True,
        "error": (
            "Managed OAuth status is not available in this Superglue OSS API version. "
            "A PARWA-owned OAuth callback is required before this provider can be marked connected."
        ),
    }

async def analyze_db_schema(
    db_connection_id: str,
    tenant_id: str,
    db_type: str,
    connection_config: Dict[str, Any],
) -> Dict[str, Any]:
    """Discover tenant database structure through read-only Superglue protocol tools.

    PostgreSQL and SQL Server expose information_schema. MongoDB exposes collection
    names and declared JSON-schema validators. No customer rows are sampled or saved.
    """
    if not is_configured():
        return {"success": False, "schema": None, "error": "Superglue not configured"}
    if not tenant_id:
        return {"success": False, "schema": None, "error": "Tenant context is required"}

    normalized_type = (db_type or "").lower()
    if normalized_type == "postgres":
        normalized_type = "postgresql"
    if normalized_type == "mssql":
        normalized_type = "sqlserver"
    if normalized_type not in {"postgresql", "sqlserver", "mongodb"}:
        return {
            "success": False,
            "schema": None,
            "error": (
                f"Automatic schema discovery for {db_type or 'this database'} is not yet supported "
                "by the configured Superglue runtime. The connection remains unverified."
            ),
        }

    system_id = namespaced_system_id(db_connection_id, tenant_id)
    system_result = await _fetch_system_record(db_connection_id, tenant_id)
    if not system_result.get("success"):
        return {
            "success": False,
            "schema": None,
            "error": system_result.get("error", "Tenant database system was not found in Superglue"),
        }
    system_url = str(system_result["record"].get("url") or "")
    supported_schemes = {
        "postgresql": ("postgres://", "postgresql://"),
        "sqlserver": ("mssql://", "sqlserver://", "odbc://"),
        "mongodb": ("mongodb://", "mongodb+srv://"),
    }
    if not system_url.startswith(supported_schemes[normalized_type]):
        return {
            "success": False,
            "schema": None,
            "error": f"The stored tenant system is not a supported {normalized_type} connection URL",
        }

    if normalized_type == "postgresql":
        request_body = {"query": (
            "SELECT table_schema, table_name, column_name, data_type, ordinal_position "
            "FROM information_schema.columns "
            "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') "
            "ORDER BY table_schema, table_name, ordinal_position LIMIT 1000"
        )}
        instruction = "Read PostgreSQL information_schema metadata only. Never read customer rows."
    elif normalized_type == "sqlserver":
        request_body = {"query": (
            "SELECT TOP 1000 TABLE_SCHEMA AS table_schema, TABLE_NAME AS table_name, "
            "COLUMN_NAME AS column_name, DATA_TYPE AS data_type, ORDINAL_POSITION AS ordinal_position "
            "FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA NOT IN ('sys', 'INFORMATION_SCHEMA') "
            "ORDER BY TABLE_SCHEMA, TABLE_NAME, ORDINAL_POSITION"
        )}
        instruction = "Read SQL Server INFORMATION_SCHEMA metadata only. Never read customer rows."
    else:
        request_body = {"operation": "listCollections"}
        instruction = "List MongoDB collection names and declared validators only. Never read documents."

    tool = {
        "id": f"parwa-schema-probe-{uuid.uuid4().hex}",
        "name": f"PARWA {normalized_type} schema metadata probe",
        "instruction": instruction,
        "inputSchema": {"type": "object", "properties": {}, "required": []},
        "steps": [{
            "id": "read_schema",
            "instruction": instruction,
            "config": {
                "type": "request",
                "method": "POST",
                "url": system_url,
                "systemId": system_id,
                "body": json.dumps(request_body),
            },
        }],
    }

    url, _ = _get_config()
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(
                f"{url}/v1/tools/run",
                headers=_system_headers(),
                json={"tool": tool, "payload": {}, "options": {"timeout": 60}},
            )
        if response.status_code != 200:
            return {
                "success": False,
                "schema": None,
                "error": f"Superglue {normalized_type} metadata discovery failed (HTTP {response.status_code})",
            }

        payload = response.json()
        if not isinstance(payload, dict) or str(payload.get("status", "")).lower() not in {"success", "completed"}:
            return {
                "success": False,
                "schema": None,
                "error": str(payload.get("error") or "Superglue metadata discovery did not succeed")[:300],
            }

        rows = None
        step_results = payload.get("stepResults")
        if isinstance(step_results, list):
            step = next(
                (item for item in step_results if isinstance(item, dict) and item.get("stepId") == "read_schema"),
                None,
            )
            if step and step.get("success") is True:
                rows = step.get("data")
        if rows is None:
            data = payload.get("data")
            if isinstance(data, list):
                rows = data
            elif isinstance(data, dict):
                rows = data.get("read_schema") or data.get("rows") or data.get("collections")

        if normalized_type == "mongodb":
            if isinstance(rows, dict):
                rows = rows.get("collections") or rows.get("items")
            if not isinstance(rows, list) or not rows:
                return {
                    "success": False,
                    "schema": None,
                    "error": "MongoDB returned no collection metadata; the database remains unverified",
                }
            collections = []
            for item in rows:
                if isinstance(item, str):
                    collection_name, validator = item, {}
                elif isinstance(item, dict):
                    collection_name = item.get("name") or item.get("collection")
                    options = item.get("options") if isinstance(item.get("options"), dict) else {}
                    validator = options.get("validator") if isinstance(options.get("validator"), dict) else {}
                else:
                    continue
                if not isinstance(collection_name, str) or not collection_name.strip():
                    continue
                json_schema = validator.get("$jsonSchema") if isinstance(validator, dict) else {}
                properties = json_schema.get("properties") if isinstance(json_schema, dict) else {}
                columns = []
                if isinstance(properties, dict):
                    for field_name, definition in properties.items():
                        if isinstance(field_name, str) and isinstance(definition, dict):
                            columns.append({
                                "name": field_name[:200],
                                "type": str(definition.get("bsonType") or definition.get("type") or "unknown")[:100],
                            })
                collection = {"name": collection_name[:200]}
                if columns:
                    collection["columns"] = columns[:100]
                collections.append(collection)
            if not collections:
                return {
                    "success": False,
                    "schema": None,
                    "error": "MongoDB metadata response contained no usable collection definitions",
                }
            return {"success": True, "schema": {
                "source": "superglue",
                "database_type": "mongodb",
                "collections": collections[:100],
                "summary": (
                    f"Discovered {len(collections)} MongoDB collections using listCollections metadata. "
                    "Field details are included only where a JSON-schema validator is declared."
                ),
                "analyzed_at": datetime.now(timezone.utc).isoformat(),
            }}

        if not isinstance(rows, list) or not rows:
            return {
                "success": False,
                "schema": None,
                "error": f"{normalized_type} returned no table/column metadata; the database remains unverified",
            }
        grouped: Dict[tuple, Dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            schema_name = str(row.get("table_schema") or "")
            table_name = str(row.get("table_name") or "")
            column_name = str(row.get("column_name") or "")
            if not schema_name or not table_name or not column_name:
                continue
            table = grouped.setdefault((schema_name, table_name), {
                "schema": schema_name, "name": table_name, "columns": [],
            })
            table["columns"].append({
                "name": column_name[:200],
                "type": str(row.get("data_type") or "unknown")[:100],
            })
        tables = list(grouped.values())
        if not tables:
            return {
                "success": False,
                "schema": None,
                "error": f"{normalized_type} metadata response contained no usable table definitions",
            }
        return {"success": True, "schema": {
            "source": "superglue",
            "database_type": normalized_type,
            "tables": tables[:100],
            "summary": f"Discovered {len(tables)} {normalized_type} tables using read-only information_schema metadata.",
            "analyzed_at": datetime.now(timezone.utc).isoformat(),
        }}
    except Exception as exc:
        logger.warning("superglue_analyze_db_schema_error: %s", str(exc)[:200])
        return {
            "success": False,
            "schema": None,
            "error": f"Could not execute the read-only {normalized_type} schema probe",
        }


def _fallback_schema(db_type: str) -> Dict[str, Any]:
    """Fallback schema when Superglue can't analyze."""
    base = {
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "source": "fallback",
        "database_type": db_type,
    }
    if db_type in ("postgresql", "mysql"):
        return {**base, "tables": [], "summary": "Relational database. Schema analysis pending — will be discovered by Superglue auto.read."}
    elif db_type == "mongodb":
        return {**base, "collections": [], "summary": "Document store. Schema analysis pending — will be discovered by Superglue auto.read."}
    elif db_type in ("snowflake", "bigquery"):
        return {**base, "schemas": [], "summary": "Data warehouse. Schema analysis pending — will be discovered by Superglue auto.read."}
    return {**base, "summary": "Custom database. Schema analysis pending."}
