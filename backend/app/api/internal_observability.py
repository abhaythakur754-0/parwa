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
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import require_platform_admin
from database.models.core import User

router = APIRouter(
    prefix="/internal/ai-observability",
    tags=["internal-ai-observability"],
)


def _require_observability_owner(
    user: User = Depends(require_platform_admin),
) -> User:
    """Require both platform-admin status and explicit single-owner allowlisting.

    SHOBH_INTERNAL_OBSERVABILITY_ADMIN_USER_IDS accepts comma-separated user IDs.
    An empty allowlist fails closed and returns the current admin's own ID so the
    operator can configure it in the deployment environment.
    """
    allowed_ids = {
        item.strip()
        for item in os.getenv("SHOBH_INTERNAL_OBSERVABILITY_ADMIN_USER_IDS", "").split(",")
        if item.strip()
    }
    current_id = str(user.id)

    if not allowed_ids:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "OWNER_ALLOWLIST_NOT_CONFIGURED",
                "message": (
                    "The private observability owner allowlist is not configured. "
                    "Set SHOBH_INTERNAL_OBSERVABILITY_ADMIN_USER_IDS to the platform "
                    "admin User ID shown below."
                ),
                "owner_user_id": current_id,
            },
        )

    if current_id not in allowed_ids:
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


def _langfuse_snapshot(days: int) -> dict[str, Any]:
    base_url = _safe_base_url()
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    project_id = os.getenv("LANGFUSE_PROJECT_ID", "").strip()

    if not (base_url and secret_key and project_id):
        return {
            "status": "not_configured",
            "configured": False,
            "base_url": base_url,
            "project_url": None,
            "window_days": days,
            "total_cost": None,
            "cost_by_model": [],
            "recent_observation_count": None,
            "recent_observations": [],
            "error_code": None,
        }

    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    headers = {
        "Authorization": f"Bearer {secret_key}",
        "langfuse-project-id": project_id,
        "Accept": "application/json",
    }

    result: dict[str, Any] = {
        "status": "unavailable",
        "configured": True,
        "base_url": base_url,
        "project_url": f"{base_url}/project/{project_id}",
        "window_days": days,
        "total_cost": None,
        "cost_by_model": [],
        "recent_observation_count": None,
        "recent_observations": [],
        "error_code": None,
    }

    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=4.0), follow_redirects=False) as client:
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
            rows = metrics_payload.get("data", []) if isinstance(metrics_payload, dict) else []
            cost_by_model = []
            for row in rows if isinstance(rows, list) else []:
                if not isinstance(row, dict):
                    continue
                cost = _number(row.get("sum_totalCost"))
                if cost is not None:
                    cost_by_model.append({
                        "model": str(row.get("providedModelName") or "Unknown model"),
                        "cost": cost,
                    })
            result["cost_by_model"] = cost_by_model
            if rows:
                result["total_cost"] = round(sum(item["cost"] for item in cost_by_model), 8)
            else:
                result["total_cost"] = 0.0
            result["status"] = "connected"

            # Fetch metadata-only recent observations. Do not request input/output,
            # prompt, completion, or customer content fields.
            observations_response = client.get(
                f"{base_url}/api/public/v2/observations",
                params={
                    "fromStartTime": start.isoformat(),
                    "toStartTime": now.isoformat(),
                    "limit": 25,
                    "fields": "core,basic,usage",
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
            result["recent_observation_count"] = len(observations)
            result["recent_observations"] = [
                {
                    "id": str(item.get("id", "")),
                    "name": str(item.get("name") or item.get("type") or "Observation"),
                    "model": str(item.get("providedModelName") or "—"),
                    "level": str(item.get("level") or "DEFAULT"),
                    "start_time": item.get("startTime"),
                    "latency_ms": _number(item.get("latency")),
                }
                for item in observations
                if isinstance(item, dict)
            ]
    except httpx.HTTPStatusError as exc:
        result["status"] = "unavailable"
        result["error_code"] = f"langfuse_http_{exc.response.status_code}"
    except (httpx.HTTPError, ValueError, TypeError):
        result["status"] = "unavailable"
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

        if latest and latest.stat().st_size <= 5_000_000:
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
            "status": "available" if latest else "no_results",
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


@router.get("/overview")
def get_private_ai_observability_overview(
    days: int = Query(7, ge=1, le=30),
    _user: User = Depends(_require_observability_owner),
) -> dict[str, Any]:
    """Return a privacy-safe overview for the explicitly allowlisted owner."""
    return {
        "access": "private_owner_only",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": days,
        "langfuse": _langfuse_snapshot(days),
        "deepeval": _load_deepeval_snapshot(),
        "privacy": {
            "customer_payloads_returned": False,
            "credentials_returned": False,
            "visible_to_tenant_users": False,
        },
    }
