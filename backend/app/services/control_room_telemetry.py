"""Privacy-safe durable telemetry writer for the SHOBH Control Room.

Telemetry is best-effort and must never stop customer ticket processing. The
ledger stores operational identifiers and outcomes, never prompts, completions,
customer messages, credentials or raw tool inputs.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger("parwa.control_room.telemetry")

_SAFE_METADATA_KEYS = {
    "node_name", "duration_ms", "lane", "route_decision", "quality_passed",
    "quality_score", "delivery_status", "crm_push_status", "loop_count",
    "provider_name", "model_name", "tool_name", "attempt_number", "error_type",
    "verified_agent_id",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _safe_metadata(metadata: Optional[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    safe: dict[str, Any] = {}
    for key, value in (metadata or {}).items():
        if key in _SAFE_METADATA_KEYS and (
            isinstance(value, (str, int, float, bool)) or value is None
        ):
            safe[key] = value
    encoded = json.dumps(safe, separators=(",", ":"), sort_keys=True)
    return encoded[:2000], safe


def _with_tenant(company_id: str):
    from app.core.tenant_context import tenant_context
    return tenant_context(company_id)


def start_operation_run(
    *, company_id: str, ticket_id: str, channel: str, pipeline_version: str = "v2"
) -> Optional[dict[str, str]]:
    """Create a run before the graph starts; telemetry failure is non-fatal."""
    if not company_id or not ticket_id:
        return None
    from database.base import SessionLocal
    from database.models.control_room import PlatformOperationEvent, PlatformOperationRun

    run_id, trace_id, started_at = str(uuid.uuid4()), str(uuid.uuid4()), _now()
    try:
        with _with_tenant(company_id):
            db = SessionLocal()
            try:
                db.add(PlatformOperationRun(
                    id=run_id, trace_id=trace_id, company_id=company_id,
                    ticket_id=ticket_id, channel=(channel or "unknown")[:50],
                    pipeline_version=(pipeline_version or "v2")[:50],
                    status="running", started_at=started_at, safe_summary_json="{}",
                ))
                db.flush()
                db.add(PlatformOperationEvent(
                    id=str(uuid.uuid4()), run_id=run_id, trace_id=trace_id,
                    company_id=company_id, ticket_id=ticket_id,
                    event_type="run.started", component_type="pipeline",
                    component_name="pipeline_dispatcher", stage_name="pipeline",
                    status="started", started_at=started_at, safe_metadata_json="{}",
                ))
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()
        return {"run_id": run_id, "trace_id": trace_id}
    except Exception as exc:
        logger.warning("control_room_run_start_failed error_type=%s", type(exc).__name__)
        return None


def record_operation_event(
    *,
    run_id: str,
    trace_id: str,
    company_id: str,
    ticket_id: str,
    event_type: str,
    component_type: str,
    component_name: str,
    stage_name: Optional[str] = None,
    status: str,
    started_at: Optional[datetime] = None,
    completed_at: Optional[datetime] = None,
    duration_ms: Optional[int] = None,
    error_code: Optional[str] = None,
    attempt_number: int = 1,
    safe_metadata: Optional[dict[str, Any]] = None,
) -> bool:
    """Append one redacted event; raw exception text is never persisted."""
    if not all((run_id, trace_id, company_id, ticket_id)):
        return False
    from database.base import SessionLocal
    from database.models.control_room import PlatformOperationEvent, PlatformOperationRun

    safe_json, safe_values = _safe_metadata(safe_metadata)
    try:
        with _with_tenant(company_id):
            db = SessionLocal()
            try:
                operation_run = db.query(PlatformOperationRun).filter(
                    PlatformOperationRun.id == run_id,
                    PlatformOperationRun.company_id == company_id,
                    PlatformOperationRun.trace_id == trace_id,
                ).first()
                if not operation_run:
                    return False
                selected_agent_id = safe_values.get("verified_agent_id")
                if isinstance(selected_agent_id, str) and 0 < len(selected_agent_id) <= 36:
                    operation_run.selected_agent_id = selected_agent_id
                db.add(PlatformOperationEvent(
                    id=str(uuid.uuid4()), run_id=run_id, trace_id=trace_id,
                    company_id=company_id, ticket_id=ticket_id,
                    event_type=(event_type or "operation.event")[:64],
                    component_type=(component_type or "pipeline")[:40],
                    component_name=(component_name or "unknown")[:120],
                    stage_name=(stage_name or "")[:120] or None,
                    provider=(safe_values.get("provider_name") or "")[:80] or None,
                    model=(safe_values.get("model_name") or "")[:120] or None,
                    tool=(safe_values.get("tool_name") or "")[:120] or None,
                    attempt_number=max(1, int(attempt_number or 1)),
                    status=(status or "unknown")[:24],
                    started_at=started_at, completed_at=completed_at,
                    duration_ms=max(0, int(duration_ms)) if duration_ms is not None else None,
                    error_code=(error_code or "")[:80] or None,
                    redacted_error_summary=(error_code or "")[:300] or None,
                    safe_metadata_json=safe_json,
                ))
                db.commit()
                return True
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()
    except Exception as exc:
        logger.warning(
            "control_room_event_write_failed event=%s component=%s error_type=%s",
            event_type, component_name, type(exc).__name__,
        )
        return False


def finish_operation_run(
    *,
    run_id: str,
    trace_id: str,
    company_id: str,
    ticket_id: str,
    status: str,
    final_ticket_status: Optional[str] = None,
    delivery_status: Optional[str] = None,
    crm_push_status: Optional[str] = None,
    safe_summary: Optional[dict[str, Any]] = None,
) -> bool:
    """Persist the final ticket, delivery and CRM outcomes independently."""
    from database.base import SessionLocal
    from database.models.control_room import PlatformOperationEvent, PlatformOperationRun

    completed_at = _now()
    allowed = {"completed", "degraded", "failed", "escalated", "cancelled"}
    final_status = status if status in allowed else "failed"
    safe_json, _ = _safe_metadata(safe_summary)
    try:
        with _with_tenant(company_id):
            db = SessionLocal()
            try:
                run = db.query(PlatformOperationRun).filter(
                    PlatformOperationRun.id == run_id,
                    PlatformOperationRun.trace_id == trace_id,
                    PlatformOperationRun.company_id == company_id,
                ).first()
                if not run:
                    return False
                started_at = run.started_at or completed_at
                # SQLite drops timezone metadata on retrieval; normalize to UTC
                # before duration math so local CI and PostgreSQL behave alike.
                if started_at.tzinfo is None:
                    started_at = started_at.replace(tzinfo=timezone.utc)
                duration_ms = max(0, int((completed_at - started_at).total_seconds() * 1000))
                run.status = final_status
                run.completed_at = completed_at
                run.duration_ms = duration_ms
                run.final_ticket_status = (final_ticket_status or "")[:50] or None
                run.delivery_status = (delivery_status or "")[:50] or None
                run.crm_push_status = (crm_push_status or "")[:50] or None
                run.safe_summary_json = safe_json
                event_safe = _safe_metadata({
                    "delivery_status": delivery_status,
                    "crm_push_status": crm_push_status,
                })[0]
                db.add(PlatformOperationEvent(
                    id=str(uuid.uuid4()), run_id=run_id, trace_id=trace_id,
                    company_id=company_id, ticket_id=ticket_id,
                    event_type="run.completed", component_type="pipeline",
                    component_name="pipeline_dispatcher", stage_name="pipeline",
                    status=final_status, started_at=started_at,
                    completed_at=completed_at, duration_ms=duration_ms,
                    safe_metadata_json=event_safe,
                ))
                db.commit()
                return True
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()
    except Exception as exc:
        logger.warning("control_room_run_finish_failed error_type=%s", type(exc).__name__)
        return False
