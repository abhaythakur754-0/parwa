"""Private, owner-only AI observability endpoints for SHOBH.

This router is deliberately separate from tenant-facing dashboard APIs.
It never returns prompts, completions, credentials, or customer payloads.
"""

from __future__ import annotations

import ipaddress
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import require_platform_admin
from database.models.core import Company, User
from database.base import get_db
from app.tasks.celery_app import app as celery_app, QUEUE_NAMES
import redis

router = APIRouter(
    prefix="/internal/ai-observability",
    tags=["internal-ai-observability"],
)


def _require_observability_owner(
    user: User = Depends(require_platform_admin),
) -> User:
    """Require both platform-admin status and explicit single-owner allowlisting.

    SHOBH_INTERNAL_OBSERVABILITY_OWNER_USER_ID accepts exactly one user ID.
    An empty allowlist fails closed and returns the current admin's own ID so the
    operator can configure it in the deployment environment.
    """
    owner_user_id = os.getenv("SHOBH_INTERNAL_OBSERVABILITY_OWNER_USER_ID", "").strip()
    current_id = str(user.id)

    if not owner_user_id:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "OWNER_ALLOWLIST_NOT_CONFIGURED",
                "message": (
                    "The private observability owner allowlist is not configured. "
                    "Set SHOBH_INTERNAL_OBSERVABILITY_OWNER_USER_ID to the platform "
                    "admin User ID shown below."
                ),
                "owner_user_id": current_id,
            },
        )

    if current_id != owner_user_id:
        raise HTTPException(
            status_code=403,
            detail={"code": "PRIVATE_DASHBOARD_FORBIDDEN", "message": "Access denied."},
        )

    return user


def _safe_base_url() -> str | None:
    value = (
        os.getenv("LANGFUSE_BASE_URL")
        or os.getenv("LANGFUSE_HOST")
        or ""
    ).strip().rstrip("/")
    if not value:
        return None

    parsed = urlparse(value)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        return None

    # Never return URL userinfo to the dashboard. A misconfigured base URL
    # may contain embedded credentials even though the normal setup uses
    # backend-only environment variables.
    try:
        host = parsed.hostname or ""
        port = parsed.port
    except ValueError:
        return None
    if not host:
        return None
    safe_host = f"[{host}]" if ":" in host else host
    safe_netloc = f"{safe_host}:{port}" if port is not None else safe_host
    parsed = parsed._replace(netloc=safe_netloc, query="", fragment="")
    value = parsed.geturl().rstrip("/")

    # Permit plain HTTP for loopback, private IPs, and unqualified Docker
    # service names (for example http://langfuse:3000). Public HTTP hosts
    # are rejected; production deployments should use HTTPS.
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        host = parsed.hostname or ""
        try:
            address = ipaddress.ip_address(host)
            if not address.is_private or address.is_link_local or address.is_multicast:
                return None
        except ValueError:
            if "." in host:
                return None
    return value


def _number(value: Any) -> float | None:
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _usage_count(observation: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    """Read token counts from Langfuse usage field variants without exposing payloads."""
    sources = [
        observation.get("usageDetails"),
        observation.get("usage"),
        observation,
    ]
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in keys:
            value = _number(source.get(key))
            if value is not None and value >= 0:
                return int(value)
    return None


def _system_snapshot(db: Session) -> dict[str, Any]:
    """Collect live infrastructure and tenant-account health without secrets."""
    database: dict[str, Any] = {"status": "unavailable", "companies": None, "users": None}
    try:
        db.execute(sql_text("SELECT 1"))
        database = {
            "status": "connected",
            "companies": int(db.query(Company).count()),
            "users": int(db.query(User).count()),
        }
    except Exception:
        database["error_code"] = "database_probe_failed"

    integrations: dict[str, Any] = {"status": "unavailable", "accounts_by_status": []}
    try:
        rows = db.execute(sql_text(
            "SELECT status, COUNT(*) AS account_count "
            "FROM superglue_tenant_accounts GROUP BY status ORDER BY status"
        )).mappings().all()
        integrations = {
            "status": "connected",
            "total_accounts": sum(int(row["account_count"]) for row in rows),
            "accounts_by_status": [
                {"status": str(row["status"] or "unknown"), "count": int(row["account_count"])}
                for row in rows
            ],
        }
    except Exception:
        # The dashboard reports unavailable rather than inventing a zero count
        # if the integration-account table is missing or temporarily unreachable.
        integrations["error_code"] = "integration_account_probe_failed"

    redis_snapshot: dict[str, Any] = {
        "status": "unavailable",
        "queue_depths": [],
    }
    try:
        broker_url = str(celery_app.conf.broker_url or "").strip()
        if broker_url:
            client = redis.Redis.from_url(
                broker_url,
                socket_connect_timeout=1,
                socket_timeout=1,
                decode_responses=True,
            )
            try:
                client.ping()
                redis_snapshot = {
                    "status": "connected",
                    "queue_depths": [
                        {"queue": queue_name, "depth": int(client.llen(queue_name))}
                        for queue_name in QUEUE_NAMES
                    ],
                }
            finally:
                client.close()
    except Exception:
        redis_snapshot["error_code"] = "redis_probe_failed"

    workers_snapshot: dict[str, Any] = {
        "status": "unavailable",
        "worker_count": None,
        "active_tasks": None,
        "reserved_tasks": None,
        "workers": [],
    }
    try:
        inspector = celery_app.control.inspect(timeout=0.5)
        stats = inspector.stats() or {}
        active = inspector.active() or {}
        reserved = inspector.reserved() or {}
        worker_names = sorted(stats.keys())
        workers_snapshot = {
            "status": "connected" if worker_names else "no_workers",
            "worker_count": len(worker_names),
            "active_tasks": sum(len(tasks or []) for tasks in active.values()),
            "reserved_tasks": sum(len(tasks or []) for tasks in reserved.values()),
            "workers": [
                {
                    "name": name,
                    "pool": (stats.get(name) or {}).get("pool", {}).get("implementation"),
                    "concurrency": (stats.get(name) or {}).get("pool", {}).get("max-concurrency"),
                }
                for name in worker_names
            ],
        }
    except Exception:
        workers_snapshot["error_code"] = "celery_inspect_failed"

    return {
        "database": database,
        "redis": redis_snapshot,
        "celery": workers_snapshot,
        "integrations": integrations,
    }


def _safe_observation_label(raw_name: Any, raw_type: Any = None) -> str:
    """Map observations to fixed labels; never surface dynamic span names."""
    name = str(raw_name or "")
    if name == "shobh.support_pipeline":
        return "Support pipeline"
    if name.startswith("shobh.pipeline.") or name.startswith("node_"):
        return "Pipeline node"
    if name.startswith("shobh.llm."):
        return "LLM generation"
    if name.startswith(("parwa.", "pipeline.")):
        return "Pipeline operation"
    if name.startswith("langgraph."):
        return "LangGraph operation"
    return str(raw_type or "Observation")[:40]


def _summarize_cost_rows(
    rows: Any, row_limit: int = 100
) -> tuple[list[dict[str, Any]], float | None, bool, str | None]:
    """Return model costs and only a complete total, never a partial sum."""
    if not isinstance(rows, list):
        raise ValueError("Langfuse metrics response did not contain a data array")

    cost_by_model: list[dict[str, Any]] = []
    all_rows_have_cost = True
    for row in rows:
        if not isinstance(row, dict):
            all_rows_have_cost = False
            continue
        cost = _number(row.get("sum_totalCost"))
        if cost is None:
            all_rows_have_cost = False
            continue
        cost_by_model.append({
            "model": str(row.get("providedModelName") or "Unknown model"),
            "cost": cost,
        })

    # A full page may be truncated. Without a reliable total-row count from
    # the API, treat reaching the configured limit as incomplete.
    reached_row_limit = len(rows) >= row_limit
    complete = all_rows_have_cost and not reached_row_limit
    if not rows:
        total_cost: float | None = 0.0
    elif complete:
        total_cost = round(sum(item["cost"] for item in cost_by_model), 8)
    else:
        total_cost = None

    warning = None
    if not complete:
        warning = (
            "Cost breakdown may be incomplete: one or more model rows have "
            "no valid cost, or Langfuse reached the 100-row limit. Total withheld."
        )
    return cost_by_model, total_cost, complete, warning


def _langfuse_snapshot(days: int) -> dict[str, Any]:
    base_url = _safe_base_url()
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    # Langfuse calls the project identifier the Public Key (pk-lf-...).
    # LANGFUSE_PROJECT_ID remains a compatibility fallback for earlier setups.
    project_id = (
        os.getenv("LANGFUSE_PUBLIC_KEY", "")
        or os.getenv("LANGFUSE_PROJECT_ID", "")
    ).strip()

    if not (base_url and secret_key and project_id):
        return {
            "status": "not_configured",
            "configured": False,
            "tracing_configured": False,
            "base_url": base_url,
            "project_url": None,
            "window_days": days,
            "total_cost": None,
            "cost_by_model": [],
            "cost_data_complete": None,
            "cost_data_warning": None,
            "recent_observation_count": None,
            "sampled_error_count": None,
            "sampled_error_rate": None,
            "sampled_average_latency_ms": None,
            "sampled_input_tokens": None,
            "sampled_output_tokens": None,
            "recent_observations": [],
            "error_code": None,
        }

    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    # Langfuse Public API uses the project secret as a Bearer token and
    # the project public key/ID in the langfuse-project-id header.
    headers = {
        "Authorization": f"Bearer {secret_key}",
        "langfuse-project-id": project_id,
        "Accept": "application/json",
    }

    result: dict[str, Any] = {
        "status": "unavailable",
        "configured": True,
        "tracing_configured": bool(base_url and public_key and secret_key),
        "base_url": base_url,
        "project_url": f"{base_url}/project/{project_id}",
        "window_days": days,
        "total_cost": None,
        "cost_by_model": [],
        "cost_data_complete": None,
        "cost_data_warning": None,
        "recent_observation_count": None,
        "sampled_error_count": None,
        "sampled_error_rate": None,
        "sampled_average_latency_ms": None,
        "sampled_input_tokens": None,
        "sampled_output_tokens": None,
        "recent_observations": [],
        "error_code": None,
    }

    try:
        with httpx.Client(timeout=httpx.Timeout(3.0, connect=1.5), follow_redirects=False) as client:
            # Metrics API v2: aggregate actual recorded cost by model.
            metrics_query = {
                "view": "observations",
                "metrics": [{"measure": "totalCost", "aggregation": "sum"}],
                "dimensions": [{"field": "providedModelName"}],
                "filters": [],
                "fromTimestamp": start.isoformat(),
                "toTimestamp": now.isoformat(),
                "orderBy": [{"field": "sum_totalCost", "direction": "desc"}],
                "config": {"row_limit": 100},
            }
            metrics_response = client.get(
                f"{base_url}/api/public/v2/metrics",
                params={"query": json.dumps(metrics_query, separators=(",", ":"))},
                headers=headers,
            )
            metrics_response.raise_for_status()
            metrics_payload = metrics_response.json()
            rows = metrics_payload.get("data") if isinstance(metrics_payload, dict) else None
            (
                result["cost_by_model"],
                result["total_cost"],
                result["cost_data_complete"],
                result["cost_data_warning"],
            ) = _summarize_cost_rows(rows, row_limit=100)
            # Fetch metadata-only recent observations before declaring the
            # connection healthy; a partial response is not a healthy snapshot. Do not request input/output,
            # prompt, completion, or customer content fields.
            observations_response = client.get(
                f"{base_url}/api/public/v2/observations",
                params={
                    "fromStartTime": start.isoformat(),
                    "toStartTime": now.isoformat(),
                    "limit": 25,
                    "fields": "core,basic,usage,metrics,model",
                },
                headers=headers,
            )
            observations_response.raise_for_status()
            observations_payload = observations_response.json()
            observations = (
                observations_payload.get("data", [])
                if isinstance(observations_payload, dict)
                else []
            )
            observations = observations if isinstance(observations, list) else []
            observations = [item for item in observations if isinstance(item, dict)]
            result["recent_observation_count"] = len(observations)

            # These are sample-derived values from at most 25 metadata rows,
            # not whole-period totals. Missing usage fields remain null.
            sampled_errors = sum(
                1 for item in observations
                if str(item.get("level") or "").upper() == "ERROR"
            )
            result["sampled_error_count"] = sampled_errors
            result["sampled_error_rate"] = (
                round(sampled_errors / len(observations), 4) if observations else None
            )
            # Langfuse reports observation latency in seconds; convert to ms
            # before exposing it to this dashboard.
            latencies = [
                value * 1000
                for item in observations
                if (value := _number(item.get("latency"))) is not None and value >= 0
            ]
            result["sampled_average_latency_ms"] = (
                round(sum(latencies) / len(latencies), 2) if latencies else None
            )
            input_tokens = [
                value for item in observations
                if (value := _usage_count(
                    item,
                    ("input", "inputUsage", "inputTokens", "input_tokens", "promptTokens", "prompt_tokens"),
                )) is not None
            ]
            output_tokens = [
                value for item in observations
                if (value := _usage_count(
                    item,
                    ("output", "outputUsage", "outputTokens", "output_tokens", "completionTokens", "completion_tokens"),
                )) is not None
            ]
            result["sampled_input_tokens"] = sum(input_tokens) if input_tokens else None
            result["sampled_output_tokens"] = sum(output_tokens) if output_tokens else None

            safe_observations = []
            for item in observations:
                safe_observations.append({
                    "id": str(item.get("id", "")),
                    "name": _safe_observation_label(item.get("name"), item.get("type")),
                    "model": str(item.get("providedModelName") or item.get("model") or "—"),
                    "level": str(item.get("level") or "DEFAULT"),
                    "start_time": item.get("startTime"),
                    "input_tokens": _usage_count(
                        item,
                        ("input", "inputUsage", "inputTokens", "input_tokens", "promptTokens", "prompt_tokens"),
                    ),
                    "output_tokens": _usage_count(
                        item,
                        ("output", "outputUsage", "outputTokens", "output_tokens", "completionTokens", "completion_tokens"),
                    ),
                    "latency_ms": (
                        round(value * 1000, 2)
                        if (value := _number(item.get("latency"))) is not None and value >= 0
                        else None
                    ),
                })
            result["recent_observations"] = safe_observations
            result["status"] = "connected"
    except httpx.HTTPStatusError as exc:
        result["status"] = "unavailable"
        result["total_cost"] = None
        result["cost_by_model"] = []
        result["cost_data_complete"] = None
        result["cost_data_warning"] = None
        result["recent_observation_count"] = None
        result["sampled_error_count"] = None
        result["sampled_error_rate"] = None
        result["sampled_average_latency_ms"] = None
        result["sampled_input_tokens"] = None
        result["sampled_output_tokens"] = None
        result["recent_observations"] = []
        result["error_code"] = f"langfuse_http_{exc.response.status_code}"
    except (httpx.HTTPError, ValueError, TypeError):
        result["status"] = "unavailable"
        result["total_cost"] = None
        result["cost_by_model"] = []
        result["cost_data_complete"] = None
        result["cost_data_warning"] = None
        result["recent_observation_count"] = None
        result["sampled_error_count"] = None
        result["sampled_error_rate"] = None
        result["sampled_average_latency_ms"] = None
        result["sampled_input_tokens"] = None
        result["sampled_output_tokens"] = None
        result["recent_observations"] = []
        result["error_code"] = "langfuse_connection_or_response_error"

    return result


def _load_deepeval_snapshot() -> dict[str, Any]:
    configured_folder = os.getenv("DEEPEVAL_RESULTS_FOLDER", "").strip()
    if configured_folder:
        folder = Path(configured_folder).expanduser()
        if not folder.is_absolute():
            folder = Path.cwd() / folder
    else:
        folder = Path(__file__).resolve().parents[2] / "evals" / "results"

    try:
        folder = folder.resolve()
        if not folder.exists() or not folder.is_dir():
            return {
                "status": "no_results",
                "results_folder_configured": bool(configured_folder),
                "available_runs": 0,
                "latest_run": None,
            }

        files = sorted(
            folder.glob("test_run_*.json"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        latest = files[0] if files else None
        latest_summary = None
        latest_too_large = bool(latest and latest.stat().st_size > 5_000_000)

        if latest and not latest_too_large:
            try:
                payload = json.loads(latest.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    cases = (
                        payload.get("test_cases")
                        or payload.get("testCases")
                        or payload.get("test_results")
                        or payload.get("testResults")
                        or []
                    )
                    cases = cases if isinstance(cases, list) else []
                    passed = sum(
                        1 for case in cases
                        if isinstance(case, dict)
                        and (case.get("success") is True or case.get("passed") is True)
                    )
                    failed = sum(
                        1 for case in cases
                        if isinstance(case, dict)
                        and (case.get("success") is False or case.get("passed") is False)
                    )
                    latest_summary = {
                        "file": latest.name,
                        "created_at": datetime.fromtimestamp(
                            latest.stat().st_mtime, timezone.utc
                        ).isoformat(),
                        "total_cases": len(cases) if cases else None,
                        "passed_cases": passed if cases else None,
                        "failed_cases": failed if cases else None,
                    }
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                latest_summary = {
                    "file": latest.name,
                    "created_at": datetime.fromtimestamp(
                        latest.stat().st_mtime, timezone.utc
                    ).isoformat(),
                    "total_cases": None,
                    "passed_cases": None,
                    "failed_cases": None,
                }

        return {
            "status": "unavailable" if latest_too_large else "available" if latest else "no_results",
            "results_folder_configured": bool(configured_folder),
            "available_runs": len(files),
            "latest_run": latest_summary,
        }
    except OSError:
        return {
            "status": "unavailable",
            "results_folder_configured": bool(configured_folder),
            "available_runs": 0,
            "latest_run": None,
        }


@router.get("/access")
def get_private_ai_observability_access(
    _user: User = Depends(_require_observability_owner),
) -> dict[str, str]:
    """Lightweight owner check used before rendering the private page."""
    return {"access": "private_owner_only"}


@router.get("/overview")
def get_private_ai_observability_overview(
    days: int = Query(7, ge=1, le=30),
    _user: User = Depends(_require_observability_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return a privacy-safe live operations snapshot for the allowlisted owner."""
    return {
        "access": "private_owner_only",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": days,
        "system": _system_snapshot(db),
        "langfuse": _langfuse_snapshot(days),
        "deepeval": _load_deepeval_snapshot(),
        "privacy": {
            "customer_payloads_returned": False,
            "credentials_returned": False,
            "visible_to_tenant_users": False,
        },
    }
