"""Private, owner-only SHOBH Control Room API.

The platform owner is a database-provisioned platform administrator with the
owner role. An optional server-side allowlist can narrow access further.
Tenant owners and company administrators do not qualify.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from typing import FrozenSet, Optional

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import require_platform_admin
from app.exceptions import AuthorizationError, NotFoundError
from database.base import get_db
from database.models.control_room import PlatformOperationEvent, PlatformOperationRun
from database.models.core import Company, User

OWNER_ALLOWLIST_ENV = "SHOBH_CONTROL_ROOM_OWNER_USER_IDS"
router = APIRouter(prefix="/api/admin/control-room", tags=["control-room"])


def _parse_owner_user_ids(raw_value: str | None) -> FrozenSet[str]:
    return frozenset(value.strip() for value in (raw_value or "").split(",") if value.strip())


def _is_allowlisted_platform_owner(
    user_id: str, is_platform_admin: bool, role: str, owner_user_ids: FrozenSet[str]
) -> bool:
    if not is_platform_admin or role != "owner" or not user_id:
        return False
    return not owner_user_ids or user_id in owner_user_ids


def require_control_room_owner(user: User = Depends(require_platform_admin)) -> User:
    allowlist = _parse_owner_user_ids(os.getenv(OWNER_ALLOWLIST_ENV, ""))
    if not _is_allowlisted_platform_owner(
        str(getattr(user, "id", "")),
        bool(getattr(user, "is_platform_admin", False)),
        str(getattr(user, "role", "")),
        allowlist,
    ):
        raise AuthorizationError(message="Insufficient permissions", details=None)
    return user


def _safe_json(value: Optional[str]) -> dict:
    try:
        decoded = json.loads(value or "{}")
        return decoded if isinstance(decoded, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


@router.get("/overview", summary="Owner-only Control Room operational overview")
def get_control_room_overview(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Session = Depends(get_db),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    counts = {
        "running": db.query(func.count(PlatformOperationRun.id)).filter(
            PlatformOperationRun.status == "running"
        ).scalar() or 0,
        "completed": db.query(func.count(PlatformOperationRun.id)).filter(
            PlatformOperationRun.status == "completed", PlatformOperationRun.started_at >= since
        ).scalar() or 0,
        "degraded": db.query(func.count(PlatformOperationRun.id)).filter(
            PlatformOperationRun.status == "degraded", PlatformOperationRun.started_at >= since
        ).scalar() or 0,
        "failed": db.query(func.count(PlatformOperationRun.id)).filter(
            PlatformOperationRun.status == "failed", PlatformOperationRun.started_at >= since
        ).scalar() or 0,
        "escalated": db.query(func.count(PlatformOperationRun.id)).filter(
            PlatformOperationRun.status == "escalated", PlatformOperationRun.started_at >= since
        ).scalar() or 0,
    }
    total_7d = db.query(func.count(PlatformOperationRun.id)).filter(
        PlatformOperationRun.started_at >= since
    ).scalar() or 0
    last_run_at = db.query(func.max(PlatformOperationRun.started_at)).scalar()
    return {
        "control_room": "SHOBH", "access_scope": "platform_owner", "mode": "read_only",
        "phase": "durable_telemetry", "implementation_status": "in_progress",
        "data_source": "platform_operation_runs",
        "window": {"days": 7, "from": since.isoformat(), "to": now.isoformat()},
        "counts": counts, "total_runs_7d": int(total_7d),
        "last_run_at": last_run_at.isoformat() if last_run_at else None,
        "observed_at": now.isoformat(), "mutations_enabled": False,
    }


@router.get("/operations", summary="Owner-only recent pipeline operations")
def list_control_room_operations(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    status: Optional[str] = Query(None, max_length=24),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    query = db.query(PlatformOperationRun, Company.name).join(
        Company, Company.id == PlatformOperationRun.company_id
    )
    if status:
        query = query.filter(PlatformOperationRun.status == status)
    total = query.count()
    rows = query.order_by(PlatformOperationRun.started_at.desc()).offset(
        (page - 1) * per_page
    ).limit(per_page).all()
    return {
        "items": [{
            "run_id": run.id, "trace_id": run.trace_id,
            "company_id": run.company_id, "company_name": company_name,
            "ticket_id": run.ticket_id, "channel": run.channel,
            "variant_tier": run.variant_tier, "pipeline_version": run.pipeline_version,
            "status": run.status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "duration_ms": run.duration_ms, "final_ticket_status": run.final_ticket_status,
            "delivery_status": run.delivery_status, "crm_push_status": run.crm_push_status,
        } for run, company_name in rows],
        "total": int(total), "page": page, "per_page": per_page,
    }


@router.get("/runs/{run_id}", summary="Owner-only pipeline run trace")
def get_control_room_run(
    run_id: str,
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Session = Depends(get_db),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    run = db.query(PlatformOperationRun).filter(PlatformOperationRun.id == run_id).first()
    if not run:
        raise NotFoundError(message="Operation run not found")
    events = db.query(PlatformOperationEvent).filter(
        PlatformOperationEvent.run_id == run.id,
        PlatformOperationEvent.company_id == run.company_id,
    ).order_by(PlatformOperationEvent.created_at.asc(), PlatformOperationEvent.id.asc()).all()
    return {
        "run": {
            "run_id": run.id, "trace_id": run.trace_id,
            "company_id": run.company_id, "ticket_id": run.ticket_id,
            "channel": run.channel, "variant_tier": run.variant_tier,
            "pipeline_version": run.pipeline_version, "status": run.status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "duration_ms": run.duration_ms, "final_ticket_status": run.final_ticket_status,
            "delivery_status": run.delivery_status, "crm_push_status": run.crm_push_status,
            "safe_summary": _safe_json(run.safe_summary_json),
        },
        "events": [{
            "event_id": e.id, "event_type": e.event_type,
            "component_type": e.component_type, "component_name": e.component_name,
            "stage_name": e.stage_name, "provider": e.provider, "model": e.model,
            "tool": e.tool, "attempt_number": e.attempt_number, "status": e.status,
            "started_at": e.started_at.isoformat() if e.started_at else None,
            "completed_at": e.completed_at.isoformat() if e.completed_at else None,
            "duration_ms": e.duration_ms, "error_code": e.error_code,
            "redacted_error_summary": e.redacted_error_summary,
            "safe_metadata": _safe_json(e.safe_metadata_json),
            "created_at": e.created_at.isoformat() if e.created_at else None,
        } for e in events],
    }
