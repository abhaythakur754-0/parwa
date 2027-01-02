"""Private, owner-only SHOBH Control Room API."""
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import FrozenSet, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import and_, case, func, or_, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import require_platform_admin
from app.exceptions import AuthorizationError, NotFoundError
from app.core.control_room_db import get_control_room_db
from database.models.control_room import PlatformOperationEvent, PlatformOperationRun
from database.models.core import Agent, Company, User
from database.models.variant_engine import AIAgentAssignment
from database.models.ai_pipeline import APIProvider, ModelUsageLog, ServiceConfig
from database.models.analytics import QAScore
from database.models.billing import Transaction
from database.models.billing_extended import UsageRecord
from database.models.integration import AuditTrail, Integration
from database.models.jarvis import JarvisMessageQueue
from database.models.tickets import Channel, Ticket
from database.models.qa_score import QAReportCard

logger = logging.getLogger("parwa.control_room.api")
OWNER_ALLOWLIST_ENV = "SHOBH_CONTROL_ROOM_OWNER_USER_IDS"
router = APIRouter(prefix="/api/admin/control-room", tags=["control-room"])


def _parse_owner_user_ids(raw_value: str | None) -> FrozenSet[str]:
    return frozenset(value.strip() for value in (raw_value or "").split(",") if value.strip())


def _control_room_requires_explicit_owner_allowlist() -> bool:
    """Fail closed for production-like or unrecognized environments."""
    configured_environment = os.getenv("ENVIRONMENT")
    if configured_environment is not None:
        normalized = configured_environment.strip().lower()
        return normalized not in {"development", "dev", "test", "testing", "local"}

    try:
        from app.config import get_settings

        normalized = str(getattr(get_settings(), "ENVIRONMENT", "production")).strip().lower()
        return normalized not in {"development", "dev", "test", "testing", "local"}
    except Exception as exc:
        logger.error(
            "control_room_environment_detection_failed error_type=%s",
            type(exc).__name__,
        )
        return True


def _is_allowlisted_platform_owner(
    user_id: str,
    is_platform_admin: bool,
    role: str,
    owner_user_ids: FrozenSet[str],
    require_explicit_allowlist: bool = False,
) -> bool:
    if not is_platform_admin or role != "owner" or not user_id:
        return False
    if require_explicit_allowlist and not owner_user_ids:
        return False
    return not owner_user_ids or user_id in owner_user_ids


def require_control_room_owner(user: User = Depends(require_platform_admin)) -> User:
    allowlist = _parse_owner_user_ids(os.getenv(OWNER_ALLOWLIST_ENV, ""))
    require_explicit_allowlist = _control_room_requires_explicit_owner_allowlist()
    if not _is_allowlisted_platform_owner(
        str(getattr(user, "id", "")),
        bool(getattr(user, "is_platform_admin", False)),
        str(getattr(user, "role", "")),
        allowlist,
        require_explicit_allowlist=require_explicit_allowlist,
    ):
        if require_explicit_allowlist and not allowlist:
            logger.error(
                "control_room_owner_access_denied reason=production_owner_allowlist_missing"
            )
        raise AuthorizationError(message="Insufficient permissions", details=None)
    return user


def _safe_json(value: Optional[str]) -> dict:
    try:
        decoded = json.loads(value or "{}")
        return decoded if isinstance(decoded, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _ledger_unavailable(
    response: Response, db: Optional[Session], operation: str, reason: str = "ledger_query_failed"
) -> dict:
    """Return explicit unknown data rather than silently replacing errors with zero."""
    if db is not None:
        try:
            db.rollback()
        except Exception:
            pass
    response.status_code = 503
    response.headers["Cache-Control"] = "no-store"
    logger.warning("control_room_ledger_unavailable operation=%s", operation)
    source_by_operation = {
        "overview": "companies, users, tickets, platform_operation_runs",
        "operations": "platform_operation_runs + platform_operation_events",
        "agents": "ai_agent_assignments + platform_operation_runs",
        "run": "platform_operation_runs + platform_operation_events",
        "insights": "model_usage_logs, qa_scores, agents, integrations, audit_trail, transactions",
        "quality": "qa_report_card + companies",
        "models": "api_providers + service_configs + model_usage_logs",
        "integrations": "integrations + channels + tickets",
        "companies": "companies + users + tickets + agents + integrations",
        "incidents": "platform_operation_runs + platform_operation_events",
        "audit": "audit_trail + companies",
        "usage": "usage_records + model_usage_logs + transactions",
    }
    base = {
        "access_scope": "platform_owner",
        "telemetry_status": "unavailable",
        "data_source": source_by_operation.get(operation, "unavailable"),
        "unavailable_reason": reason,
        "mutations_enabled": False,
    }
    if operation == "overview":
        return {
            **base,
            "control_room": "SHOBH",
            "mode": "read_only",
            "phase": "durable_telemetry",
            "implementation_status": "in_progress",
            "counts": None,
            "total_runs_7d": None,
            "last_run_at": None,
            "company_counts": None,
            "active_users": None,
            "ticket_counts": None,
            "observed_at": datetime.now(timezone.utc).isoformat(),
        }
    if operation in ("operations", "agents", "quality", "models", "integrations", "companies", "incidents", "audit", "usage"):
        payload = {**base, "items": None, "total": None, "page": None, "per_page": None}
        if operation in ("agents", "quality", "models", "integrations", "companies", "incidents", "audit", "usage"):
            payload["summary"] = None
        if operation == "quality":
            payload["by_channel"] = None
            payload["top_flag_reasons"] = None
        if operation == "models":
            payload["providers"] = None
            payload["model_usage"] = None
        if operation == "integrations":
            payload["integration_groups"] = None
            payload["channels"] = None
            payload["ticket_activity_by_channel"] = None
        return payload
    return {**base, "run": None, "events": None}


@router.get("/overview", summary="Owner-only Control Room operational overview")
def get_control_room_overview(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(response, None, "overview", "platform_reader_not_configured_or_unavailable")
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    try:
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

        company_row = db.query(
            func.count(Company.id),
            func.count(Company.id).filter(Company.subscription_status == "active"),
        ).one()
        company_counts = {"total": int(company_row[0]), "active": int(company_row[1])}
        active_users = db.query(func.count(User.id)).filter(
            User.is_active.is_(True)
        ).scalar() or 0
        ticket_since = since.replace(tzinfo=None)
        ticket_row = db.query(
            func.count(Ticket.id).filter(Ticket.created_at >= ticket_since),
            func.count(Ticket.id).filter(Ticket.status.notin_(("resolved", "closed"))),
            func.count(Ticket.id).filter(Ticket.status.in_(("processing", "in_progress"))),
            func.count(Ticket.id).filter(Ticket.status == "reopened"),
            func.count(Ticket.id).filter(Ticket.status.in_(("awaiting_human", "review_needed"))),
        ).one()
        ticket_counts = {
            "received_7d": int(ticket_row[0]),
            "open_backlog": int(ticket_row[1]),
            "processing": int(ticket_row[2]),
            "reopened": int(ticket_row[3]),
            "needs_review": int(ticket_row[4]),
        }
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "overview")

    return {
        "control_room": "SHOBH",
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "mode": "read_only",
        "phase": "durable_telemetry",
        "implementation_status": "in_progress",
        "data_source": "companies, users, tickets, platform_operation_runs",
        "window": {"days": 7, "from": since.isoformat(), "to": now.isoformat()},
        "counts": counts,
        "total_runs_7d": int(total_7d),
        "company_counts": company_counts,
        "active_users": int(active_users),
        "ticket_counts": ticket_counts,
        "last_run_at": last_run_at.isoformat() if last_run_at else None,
        "observed_at": now.isoformat(),
        "mutations_enabled": False,
    }


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@router.get("/operations", summary="Owner-only filtered pipeline operations")
def list_control_room_operations(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
    status: Optional[str] = Query(None, max_length=24),
    company: Optional[str] = Query(None, max_length=255),
    ticket_id: Optional[str] = Query(None, max_length=64),
    channel: Optional[str] = Query(None, max_length=50),
    agent_id: Optional[str] = Query(None, max_length=64),
    pipeline_version: Optional[str] = Query(None, max_length=50),
    provider: Optional[str] = Query(None, max_length=80),
    from_ts: Optional[datetime] = Query(None, alias="from"),
    to_ts: Optional[datetime] = Query(None, alias="to"),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(response, None, "operations", "platform_reader_not_configured_or_unavailable")

    from_ts = _as_utc(from_ts)
    to_ts = _as_utc(to_ts)
    if from_ts and to_ts and from_ts > to_ts:
        raise HTTPException(status_code=422, detail="The start time must be before the end time")

    try:
        query = db.query(PlatformOperationRun, Company.name).join(
            Company, Company.id == PlatformOperationRun.company_id
        )
        if status:
            query = query.filter(PlatformOperationRun.status == status.strip())
        if company:
            company_value = company.strip()
            if company_value:
                try:
                    company_id = str(UUID(company_value))
                except ValueError:
                    escaped = company_value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    query = query.filter(Company.name.ilike(f"%{escaped}%", escape="\\"))
                else:
                    query = query.filter(PlatformOperationRun.company_id == company_id)
        if ticket_id:
            query = query.filter(PlatformOperationRun.ticket_id == ticket_id.strip())
        if channel:
            query = query.filter(PlatformOperationRun.channel == channel.strip())
        if agent_id:
            query = query.filter(PlatformOperationRun.selected_agent_id == agent_id.strip())
        if pipeline_version:
            query = query.filter(PlatformOperationRun.pipeline_version == pipeline_version.strip())
        if provider:
            provider_runs = db.query(PlatformOperationEvent.run_id).filter(
                PlatformOperationEvent.provider == provider.strip()
            )
            query = query.filter(PlatformOperationRun.id.in_(provider_runs))
        if from_ts:
            query = query.filter(PlatformOperationRun.started_at >= from_ts)
        if to_ts:
            query = query.filter(PlatformOperationRun.started_at <= to_ts)

        total = query.count()
        rows = query.order_by(PlatformOperationRun.started_at.desc()).offset(
            (page - 1) * per_page
        ).limit(per_page).all()
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "operations")

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "data_source": "platform_operation_runs + platform_operation_events",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "filters": {
            "status": status,
            "company": company,
            "ticket_id": ticket_id,
            "channel": channel,
            "agent_id": agent_id,
            "pipeline_version": pipeline_version,
            "provider": provider,
            "from": from_ts.isoformat() if from_ts else None,
            "to": to_ts.isoformat() if to_ts else None,
        },
        "items": [{
            "run_id": run.id,
            "trace_id": run.trace_id,
            "company_id": run.company_id,
            "company_name": company_name,
            "ticket_id": run.ticket_id,
            "selected_agent_id": run.selected_agent_id,
            "channel": run.channel,
            "variant_tier": run.variant_tier,
            "pipeline_version": run.pipeline_version,
            "status": run.status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "duration_ms": run.duration_ms,
            "final_ticket_status": run.final_ticket_status,
            "delivery_status": run.delivery_status,
            "crm_push_status": run.crm_push_status,
        } for run, company_name in rows],
        "total": int(total),
        "page": page,
        "per_page": per_page,
    }


@router.get("/agents", summary="Owner-only agent inventory and recorded execution metrics")
def list_control_room_agents(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
    company: Optional[str] = Query(None, max_length=255),
    status: Optional[str] = Query(None, max_length=50),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(response, None, "agents", "platform_reader_not_configured_or_unavailable")

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    try:
        base_query = db.query(
            AIAgentAssignment.id.label("agent_id"),
            AIAgentAssignment.company_id,
            AIAgentAssignment.agent_name,
            AIAgentAssignment.agent_role,
            AIAgentAssignment.domain,
            AIAgentAssignment.status,
            AIAgentAssignment.superglue_tool_status,
            AIAgentAssignment.approval_required,
            AIAgentAssignment.created_at,
            Company.name.label("company_name"),
        ).join(Company, Company.id == AIAgentAssignment.company_id)
        if status:
            base_query = base_query.filter(AIAgentAssignment.status == status.strip())
        if company:
            company_value = company.strip()
            if company_value:
                try:
                    company_id = str(UUID(company_value))
                except ValueError:
                    escaped = company_value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    base_query = base_query.filter(Company.name.ilike(f"%{escaped}%", escape="\\"))
                else:
                    base_query = base_query.filter(AIAgentAssignment.company_id == company_id)

        execution_stats = db.query(
            PlatformOperationRun.selected_agent_id.label("agent_id"),
            func.count(PlatformOperationRun.id).label("execution_count"),
            func.sum(case((PlatformOperationRun.status == "completed", 1), else_=0)).label("completed_count"),
            func.sum(case((PlatformOperationRun.status == "failed", 1), else_=0)).label("failed_count"),
            func.sum(case((PlatformOperationRun.status == "running", 1), else_=0)).label("running_count"),
            func.avg(PlatformOperationRun.duration_ms).label("average_latency_ms"),
        ).filter(
            PlatformOperationRun.selected_agent_id.isnot(None),
            PlatformOperationRun.started_at >= since,
        ).group_by(PlatformOperationRun.selected_agent_id).subquery()

        total = base_query.count()
        summary_row = base_query.with_entities(
            func.count(AIAgentAssignment.id),
            func.count(AIAgentAssignment.id).filter(AIAgentAssignment.status == "active"),
        ).one()
        rows = base_query.outerjoin(
            execution_stats, execution_stats.c.agent_id == AIAgentAssignment.id
        ).add_columns(
            execution_stats.c.execution_count,
            execution_stats.c.completed_count,
            execution_stats.c.failed_count,
            execution_stats.c.running_count,
            execution_stats.c.average_latency_ms,
        ).order_by(
            Company.name.asc(), AIAgentAssignment.agent_name.asc(), AIAgentAssignment.id.asc()
        ).offset((page - 1) * per_page).limit(per_page).all()
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "agents")

    agents = []
    for (
        agent_id, company_id, agent_name, agent_role, domain, agent_status,
        tool_status, approval_required, created_at, company_name,
        executions, completed, failed, running, average_latency,
    ) in rows:
        agents.append({
            "agent_id": agent_id,
            "company_id": company_id,
            "company_name": company_name,
            "name": agent_name,
            "role": agent_role,
            "domain": domain,
            "status": agent_status,
            "tool_status": tool_status,
            "approval_required": bool(approval_required),
            "created_at": created_at.isoformat() if created_at else None,
            "execution_window_days": 7,
            "executions_7d": {
                "total": int(executions or 0),
                "completed": int(completed or 0),
                "failed": int(failed or 0),
                "running": int(running or 0),
                "sample_count": int(executions or 0),
                "average_latency_ms": float(average_latency) if average_latency is not None else None,
            },
            "runtime_health": "not_instrumented",
        })

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "data_source": "ai_agent_assignments + platform_operation_runs",
        "measurement_type": "durable_and_derived",
        "window": {"days": 7, "from": since.isoformat(), "to": now.isoformat()},
        "observed_at": now.isoformat(),
        "summary": {"total": int(summary_row[0]), "active": int(summary_row[1])},
        "items": agents,
        "total": int(total),
        "page": page,
        "per_page": per_page,
        "mutations_enabled": False,
    }


@router.get("/runs/{run_id}", summary="Owner-only pipeline run trace")
def get_control_room_run(
    run_id: str,
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(response, None, "run", "platform_reader_not_configured_or_unavailable")
    try:
        run = db.query(PlatformOperationRun).filter(
            PlatformOperationRun.id == run_id
        ).first()
        if not run:
            raise NotFoundError(message="Operation run not found")
        events = db.query(PlatformOperationEvent).filter(
            PlatformOperationEvent.run_id == run.id,
            PlatformOperationEvent.company_id == run.company_id,
        ).order_by(
            PlatformOperationEvent.created_at.asc(),
            PlatformOperationEvent.id.asc(),
        ).all()
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "run")

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "run": {
            "run_id": run.id,
            "trace_id": run.trace_id,
            "company_id": run.company_id,
            "ticket_id": run.ticket_id,
            "selected_agent_id": run.selected_agent_id,
            "channel": run.channel,
            "variant_tier": run.variant_tier,
            "pipeline_version": run.pipeline_version,
            "status": run.status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "duration_ms": run.duration_ms,
            "final_ticket_status": run.final_ticket_status,
            "delivery_status": run.delivery_status,
            "crm_push_status": run.crm_push_status,
            "safe_summary": _safe_json(run.safe_summary_json),
        },
        "events": [{
            "event_id": e.id,
            "event_type": e.event_type,
            "component_type": e.component_type,
            "component_name": e.component_name,
            "stage_name": e.stage_name,
            "provider": e.provider,
            "model": e.model,
            "tool": e.tool,
            "attempt_number": e.attempt_number,
            "status": e.status,
            "started_at": e.started_at.isoformat() if e.started_at else None,
            "completed_at": e.completed_at.isoformat() if e.completed_at else None,
            "duration_ms": e.duration_ms,
            "error_code": e.error_code,
            "redacted_error_summary": e.redacted_error_summary,
            "safe_metadata": _safe_json(e.safe_metadata_json),
            "created_at": e.created_at.isoformat() if e.created_at else None,
        } for e in events],
    }

_QUALITY_FLAG_REASON_ALLOWLIST = frozenset({
    "structure_check", "logic_check", "brand_check", "tone_check",
    "delivery_check", "repeat_question", "angry_wording",
})


def _quality_flag_reasons(value: Optional[str]) -> list[str]:
    """Return fixed, reviewed reason codes without exposing free-form QA content."""
    try:
        parsed = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return sorted({
        reason for reason in parsed
        if isinstance(reason, str) and reason in _QUALITY_FLAG_REASON_ALLOWLIST
    })


@router.get("/quality", summary="Owner-only aggregate AI quality and evaluation metrics")
def get_control_room_quality(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
    days: int = Query(30, ge=1, le=365),
    company: Optional[str] = Query(None, max_length=255),
    channel: Optional[str] = Query(None, max_length=20),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(
            response, None, "quality",
            "platform_reader_not_configured_or_unavailable",
        )

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    since_db = since.replace(tzinfo=None)
    try:
        base = db.query(QAReportCard).join(
            Company, Company.id == QAReportCard.company_id
        ).filter(QAReportCard.created_at >= since_db)

        if company:
            company_value = company.strip()
            if company_value:
                try:
                    company_id = str(UUID(company_value))
                except ValueError:
                    escaped = company_value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    base = base.filter(Company.name.ilike(f"%{escaped}%", escape="\\"))
                else:
                    base = base.filter(QAReportCard.company_id == company_id)
        if channel:
            base = base.filter(QAReportCard.channel == channel.strip())

        aggregate = base.with_entities(
            func.count(QAReportCard.id).label("graded_total"),
            func.count(QAReportCard.score).label("scored_samples"),
            func.avg(QAReportCard.score).label("average_score"),
            func.sum(case((QAReportCard.overall_pass.is_(True), 1), else_=0)).label("deterministic_pass"),
            func.sum(case((QAReportCard.overall_pass.is_(False), 1), else_=0)).label("deterministic_fail"),
            func.sum(case((QAReportCard.flagged.is_(True), 1), else_=0)).label("flagged_count"),
            func.sum(case((QAReportCard.officer_status == "reviewed", 1), else_=0)).label("officer_reviewed"),
            func.sum(case((QAReportCard.officer_status == "pending", 1), else_=0)).label("officer_pending"),
            func.sum(case((QAReportCard.officer_status == "capped", 1), else_=0)).label("officer_capped"),
            func.sum(case((QAReportCard.officer_status == "error", 1), else_=0)).label("officer_error"),
            func.sum(case((QAReportCard.officer_verdict == "confirm", 1), else_=0)).label("verdict_confirm"),
            func.sum(case((QAReportCard.officer_verdict == "correct", 1), else_=0)).label("verdict_correct"),
            func.sum(case((QAReportCard.officer_verdict == "fail", 1), else_=0)).label("verdict_fail"),
            func.count(QAReportCard.officer_score).label("officer_score_samples"),
            func.avg(QAReportCard.officer_score).label("average_officer_score"),
        ).one()

        graded_total = int(aggregate.graded_total or 0)
        scored_samples = int(aggregate.scored_samples or 0)
        deterministic_pass = int(aggregate.deterministic_pass or 0)
        deterministic_fail = int(aggregate.deterministic_fail or 0)
        flagged_count = int(aggregate.flagged_count or 0)
        officer_score_samples = int(aggregate.officer_score_samples or 0)

        channels = base.with_entities(
            QAReportCard.channel, func.count(QAReportCard.id)
        ).group_by(QAReportCard.channel).order_by(
            func.count(QAReportCard.id).desc(), QAReportCard.channel.asc()
        ).all()

        reason_rows = base.filter(QAReportCard.flagged.is_(True)).with_entities(
            QAReportCard.flag_reasons_json
        ).all()
        reason_counts: dict[str, int] = {}
        for (raw_reasons,) in reason_rows:
            for reason in _quality_flag_reasons(raw_reasons):
                reason_counts[reason] = reason_counts.get(reason, 0) + 1

        flagged_query = base.filter(QAReportCard.flagged.is_(True))
        flagged_total = int(flagged_query.count())
        recent_rows = flagged_query.with_entities(
            QAReportCard.id,
            QAReportCard.company_id,
            Company.name,
            QAReportCard.conversation_id,
            QAReportCard.channel,
            QAReportCard.score,
            QAReportCard.overall_pass,
            QAReportCard.flag_reasons_json,
            QAReportCard.officer_status,
            QAReportCard.officer_verdict,
            QAReportCard.officer_score,
            QAReportCard.created_at,
        ).order_by(
            QAReportCard.created_at.desc(), QAReportCard.id.asc()
        ).offset((page - 1) * per_page).limit(per_page).all()
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "quality")

    pass_fail_samples = deterministic_pass + deterministic_fail
    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "data_source": "qa_report_card + companies",
        "measurement_type": "durable_and_derived",
        "window": {"days": days, "from": since.isoformat(), "to": now.isoformat()},
        "observed_at": now.isoformat(),
        "summary": {
            "graded_total": graded_total,
            "scored_samples": scored_samples,
            "average_deterministic_score": (
                float(aggregate.average_score)
                if aggregate.average_score is not None else None
            ),
            "deterministic_pass": deterministic_pass,
            "deterministic_fail": deterministic_fail,
            "deterministic_sample_count": pass_fail_samples,
            "deterministic_pass_rate_pct": (
                round(deterministic_pass * 100 / pass_fail_samples, 1)
                if pass_fail_samples else None
            ),
            "flagged_count": flagged_count,
            "flagged_rate_pct": (
                round(flagged_count * 100 / graded_total, 1)
                if graded_total else None
            ),
            "officer_review": {
                "reviewed": int(aggregate.officer_reviewed or 0),
                "pending": int(aggregate.officer_pending or 0),
                "capped": int(aggregate.officer_capped or 0),
                "error": int(aggregate.officer_error or 0),
                "verdicts": {
                    "confirm": int(aggregate.verdict_confirm or 0),
                    "correct": int(aggregate.verdict_correct or 0),
                    "fail": int(aggregate.verdict_fail or 0),
                },
                "score_samples": officer_score_samples,
                "average_model_judged_score": (
                    float(aggregate.average_officer_score)
                    if aggregate.average_officer_score is not None else None
                ),
            },
        },
        "by_channel": [
            {"channel": channel_name or "unknown", "count": int(count)}
            for channel_name, count in channels
        ],
        "top_flag_reasons": [
            {"reason": reason, "count": count}
            for reason, count in sorted(
                reason_counts.items(), key=lambda item: (-item[1], item[0])
            )[:10]
        ],
        "items": [{
            "record_id": record_id,
            "company_id": company_id,
            "company_name": company_name,
            "conversation_id": conversation_id,
            "channel": channel_name,
            "deterministic_score": score,
            "deterministic_pass": overall_pass,
            "flag_reasons": _quality_flag_reasons(flag_reasons_json),
            "officer_status": officer_status,
            "officer_verdict": officer_verdict,
            "officer_score": officer_score,
            "created_at": created_at.isoformat() if created_at else None,
        } for (
            record_id, company_id, company_name, conversation_id, channel_name, score,
            overall_pass, flag_reasons_json, officer_status, officer_verdict, officer_score,
            created_at,
        ) in recent_rows],
        "total": flagged_total,
        "page": page,
        "per_page": per_page,
        "mutations_enabled": False,
        "privacy_note": (
            "Customer excerpts, evidence payloads, checklists and officer notes are not "
            "exposed by this platform-wide view."
        ),
        "quality_note": (
            "CLARA results are deterministic rule/check outcomes, not proof of factual "
            "accuracy. Officer scores and verdicts are model-judged and are not ground truth. "
            "The report-card schema does not attribute these records to an agent, model or "
            "pipeline version, so those breakdowns are not available here."
        ),
    }



@router.get("/models", summary="Owner-only provider catalogue and recorded model usage")
def get_control_room_models(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
    days: int = Query(30, ge=1, le=365),
) -> dict:
    """Read stored provider configuration and usage; do not imply live health."""
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(
            response, None, "models",
            "platform_reader_not_configured_or_unavailable",
        )

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    since_db = since.replace(tzinfo=None)
    try:
        provider_rows = db.query(
            APIProvider.id,
            APIProvider.name,
            APIProvider.provider_type,
            APIProvider.is_active,
            APIProvider.created_at,
        ).order_by(APIProvider.provider_type.asc(), APIProvider.name.asc()).all()

        config_rows = db.query(
            ServiceConfig.provider_id.label("provider_id"),
            func.count(ServiceConfig.id).label("configuration_count"),
            func.sum(case((ServiceConfig.is_active.is_(True), 1), else_=0)).label("active_count"),
            func.sum(case((ServiceConfig.is_active.is_(False), 1), else_=0)).label("inactive_count"),
            func.count(func.distinct(ServiceConfig.company_id)).label("tenant_count"),
        ).group_by(ServiceConfig.provider_id).all()

        usage_rows = db.query(
            ModelUsageLog.provider_name.label("provider_name"),
            ModelUsageLog.model_name.label("model_name"),
            ModelUsageLog.status.label("status"),
            func.count(ModelUsageLog.id).label("recorded_calls"),
            func.sum(ModelUsageLog.input_tokens).label("stored_input_tokens"),
            func.sum(ModelUsageLog.output_tokens).label("stored_output_tokens"),
            func.sum(ModelUsageLog.latency_ms).label("latency_total_ms"),
            func.count(ModelUsageLog.latency_ms).label("latency_sample_count"),
            func.max(ModelUsageLog.created_at).label("last_recorded_at"),
        ).filter(
            ModelUsageLog.created_at >= since_db,
        ).group_by(
            ModelUsageLog.provider_name,
            ModelUsageLog.model_name,
            ModelUsageLog.status,
        ).order_by(
            ModelUsageLog.provider_name.asc(),
            ModelUsageLog.model_name.asc(),
            ModelUsageLog.status.asc(),
        ).all()
        configured_tenants = db.query(
            func.count(func.distinct(ServiceConfig.company_id))
        ).scalar() or 0
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "models")

    configs_by_provider: dict[str, dict[str, int]] = {}
    unlinked_configurations = 0
    unlinked_active_configurations = 0
    for row in config_rows:
        stats = {
            "total": int(row.configuration_count or 0),
            "active": int(row.active_count or 0),
            "inactive": int(row.inactive_count or 0),
            "tenant_count": int(row.tenant_count or 0),
        }
        if row.provider_id is None:
            unlinked_configurations = stats["total"]
            unlinked_active_configurations = stats["active"]
        else:
            configs_by_provider[str(row.provider_id)] = stats

    providers = []
    for provider_id, name, provider_type, catalogue_active, created_at in provider_rows:
        config = configs_by_provider.get(str(provider_id), {
            "total": 0, "active": 0, "inactive": 0, "tenant_count": 0,
        })
        providers.append({
            "provider_id": provider_id,
            "name": name,
            "provider_type": provider_type,
            "catalogue_active": bool(catalogue_active),
            "created_at": created_at.isoformat() if created_at else None,
            "stored_configurations": config,
            "runtime_health": "not_instrumented",
        })

    usage_by_model: dict[tuple[str, str], dict] = {}
    for row in usage_rows:
        key = (str(row.provider_name), str(row.model_name))
        entry = usage_by_model.setdefault(key, {
            "provider_name": row.provider_name,
            "model_name": row.model_name,
            "token_source_status": "not_recorded_by_schema",
            "recorded_calls": 0,
            "status_counts": {},
            "stored_input_tokens": 0,
            "stored_output_tokens": 0,
            "latency_total_ms": 0,
            "latency_sample_count": 0,
            "last_recorded_at": None,
        })
        count = int(row.recorded_calls or 0)
        status_name = str(row.status or "unknown")
        entry["recorded_calls"] += count
        entry["status_counts"][status_name] = entry["status_counts"].get(status_name, 0) + count
        entry["stored_input_tokens"] += int(row.stored_input_tokens or 0)
        entry["stored_output_tokens"] += int(row.stored_output_tokens or 0)
        entry["latency_total_ms"] += int(row.latency_total_ms or 0)
        entry["latency_sample_count"] += int(row.latency_sample_count or 0)
        if row.last_recorded_at and (
            entry["last_recorded_at"] is None
            or row.last_recorded_at > entry["last_recorded_at"]
        ):
            entry["last_recorded_at"] = row.last_recorded_at

    models = []
    for entry in usage_by_model.values():
        latency_samples = entry.pop("latency_sample_count")
        latency_total = entry.pop("latency_total_ms")
        last_recorded_at = entry.pop("last_recorded_at")
        models.append({
            **entry,
            "average_latency_ms": (
                round(latency_total / latency_samples, 2)
                if latency_samples else None
            ),
            "latency_sample_count": latency_samples,
            "last_recorded_at": last_recorded_at.isoformat() if last_recorded_at else None,
            "status_counts": [
                {"status": status_name, "count": count}
                for status_name, count in sorted(entry["status_counts"].items())
            ],
        })

    catalogue_provider_ids = {str(row[0]) for row in provider_rows}
    unmatched_configurations = sum(
        stats["total"] for provider_id, stats in configs_by_provider.items()
        if provider_id not in catalogue_provider_ids
    )
    unmatched_active_configurations = sum(
        stats["active"] for provider_id, stats in configs_by_provider.items()
        if provider_id not in catalogue_provider_ids
    )
    total_configurations = sum(item["total"] for item in configs_by_provider.values()) + unlinked_configurations
    active_configurations = sum(item["active"] for item in configs_by_provider.values()) + unlinked_active_configurations
    recorded_calls = sum(item["recorded_calls"] for item in models)

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "data_source": "api_providers + service_configs + model_usage_logs",
        "measurement_type": "stored_configuration_and_recorded_samples",
        "observed_at": now.isoformat(),
        "window": {"days": days, "from": since.isoformat(), "to": now.isoformat()},
        "summary": {
            "provider_catalogue_count": len(providers),
            "catalogue_active_count": sum(1 for item in providers if item["catalogue_active"]),
            "stored_configuration_count": total_configurations,
            "active_stored_configuration_count": active_configurations,
            "unlinked_configuration_count": unlinked_configurations,
            "unlinked_active_configuration_count": unlinked_active_configurations,
            "unmatched_configuration_count": unmatched_configurations,
            "unmatched_active_configuration_count": unmatched_active_configurations,
            "configured_tenant_count": int(configured_tenants),
            "recorded_call_count": recorded_calls,
            "model_count_with_recorded_usage": len(models),
        },
        "providers": providers,
        "model_usage": models,
        "coverage": {
            "usage_sample_count": recorded_calls,
            "completeness": "unverified",
            "note": (
                "Rows in model_usage_logs are recorded samples only. The current schema "
                "does not prove every runtime LLM call is logged or distinguish provider-reported "
                "tokens from estimates."
            ),
        },
        "runtime_health": {
            "status": "not_instrumented",
            "note": (
                "Provider pool cooldowns and failover circuit state are process-local. "
                "They are not presented as durable platform-wide health."
            ),
        },
        "latency_note": "Only the average of rows with a stored latency is shown; percentile latency is not persisted by this source.",
        "token_note": "Stored token counters are shown as recorded; their provider-reported versus estimated origin is not encoded in the current schema.",
        "cost_note": "Cost is unknown because no verified provider/model price history is stored.",
        "mutations_enabled": False,
    }



@router.get("/integrations", summary="Owner-only stored integration inventory and channel activity")
def get_control_room_integrations(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
    days: int = Query(30, ge=1, le=365),
) -> dict:
    """Aggregate stored integration state without reading credentials or settings."""
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(
            response, None, "integrations",
            "platform_reader_not_configured_or_unavailable",
        )

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    since_db = since.replace(tzinfo=None)
    try:
        integration_rows = db.query(
            Integration.integration_type.label("integration_type"),
            Integration.status.label("stored_status"),
            func.count(Integration.id).label("integration_count"),
            func.count(func.distinct(Integration.company_id)).label("tenant_count"),
            func.max(Integration.last_sync).label("last_sync_recorded_at"),
            func.max(Integration.updated_at).label("last_configuration_update"),
        ).group_by(
            Integration.integration_type,
            Integration.status,
        ).order_by(
            Integration.integration_type.asc(),
            Integration.status.asc(),
        ).all()

        integration_totals = db.query(
            func.count(Integration.id),
            func.count(func.distinct(Integration.company_id)),
        ).one()

        channel_rows = db.query(
            Channel.id,
            Channel.name,
            Channel.channel_type,
            Channel.is_active,
            Channel.created_at,
        ).order_by(Channel.channel_type.asc(), Channel.name.asc()).all()

        ticket_rows = db.query(
            Ticket.channel.label("channel"),
            func.count(Ticket.id).label("ticket_count"),
            func.max(Ticket.created_at).label("last_ticket_at"),
        ).filter(
            Ticket.created_at >= since_db,
        ).group_by(Ticket.channel).order_by(Ticket.channel.asc()).all()
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "integrations")

    groups = [{
        "integration_type": row.integration_type or "unknown",
        "stored_status": row.stored_status or "unknown",
        "integration_count": int(row.integration_count or 0),
        "tenant_count": int(row.tenant_count or 0),
        "last_sync_recorded_at": (
            row.last_sync_recorded_at.isoformat()
            if row.last_sync_recorded_at else None
        ),
        "last_configuration_update": (
            row.last_configuration_update.isoformat()
            if row.last_configuration_update else None
        ),
    } for row in integration_rows]

    channels = [{
        "channel_id": channel_id,
        "name": name,
        "channel_type": channel_type,
        "catalogue_active": bool(is_active),
        "created_at": created_at.isoformat() if created_at else None,
    } for channel_id, name, channel_type, is_active, created_at in channel_rows]

    ticket_activity = [{
        "channel": channel_name or "unknown",
        "ticket_count": int(ticket_count or 0),
        "last_ticket_at": last_ticket_at.isoformat() if last_ticket_at else None,
    } for channel_name, ticket_count, last_ticket_at in ticket_rows]

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "data_source": "integrations + channels + tickets",
        "measurement_type": "stored_configuration_and_ticket_activity",
        "observed_at": now.isoformat(),
        "window": {"days": days, "from": since.isoformat(), "to": now.isoformat()},
        "summary": {
            "integration_count": int(integration_totals[0] or 0),
            "integration_type_status_groups": len(groups),
            "tenants_with_integrations": int(integration_totals[1] or 0),
            "channel_catalogue_count": len(channels),
            "active_channel_catalogue_count": sum(1 for item in channels if item["catalogue_active"]),
            "tickets_seen_in_window": sum(item["ticket_count"] for item in ticket_activity),
            "channels_with_ticket_activity": len(ticket_activity),
        },
        "integration_groups": groups,
        "channels": channels,
        "ticket_activity_by_channel": ticket_activity,
        "integration_status_note": (
            "Integration status and last_sync are stored fields. They are not a live "
            "credential test or proof that an external provider is reachable now."
        ),
        "channel_activity_note": (
            "Ticket counts show recorded ticket intake by channel. They do not measure "
            "message delivery success or Socket.IO event delivery."
        ),
        "health_check_note": (
            "The latest integration test outcome is currently stored inside the general "
            "settings JSON field. This endpoint deliberately does not read that field."
        ),
        "mutations_enabled": False,
    }



@router.get("/companies", summary="Owner-only platform company and account overview")
def list_control_room_companies(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=255),
    subscription_status: Optional[str] = Query(None, max_length=50),
) -> dict:
    """List tenant-level aggregates without exposing user/customer PII or secrets."""
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(
            response, None, "companies",
            "platform_reader_not_configured_or_unavailable",
        )

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=30)
    since_db = since.replace(tzinfo=None)
    try:
        # Do not hydrate the Company ORM entity: the dedicated production reader
        # has column-level grants and must never select billing identifiers or other
        # unrelated tenant metadata.
        base = db.query(
            Company.id.label("company_id"),
            Company.name.label("name"),
            Company.industry.label("industry"),
            Company.subscription_tier.label("subscription_tier"),
            Company.subscription_status.label("subscription_status"),
            Company.mode.label("mode"),
            Company.created_at.label("created_at"),
            Company.is_trial.label("is_trial"),
            Company.trial_started_at.label("trial_started_at"),
            Company.trial_ends_at.label("trial_ends_at"),
            Company.trial_tickets_used.label("trial_tickets_used"),
        )
        if search:
            search_value = search.strip()
            if search_value:
                escaped = search_value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                pattern = f"%{escaped}%"
                base = base.filter(or_(
                    Company.name.ilike(pattern, escape="\\"),
                    Company.id.ilike(pattern, escape="\\"),
                ))
        if subscription_status:
            status_value = subscription_status.strip()
            if status_value:
                base = base.filter(Company.subscription_status == status_value)

        total = base.count()
        summary_row = base.with_entities(
            func.count(Company.id),
            func.sum(case((Company.subscription_status == "active", 1), else_=0)),
            func.sum(case((Company.is_trial.is_(True), 1), else_=0)),
        ).one()

        user_stats = db.query(
            User.company_id.label("company_id"),
            func.count(User.id).label("user_count"),
            func.sum(case((User.is_active.is_(True), 1), else_=0)).label("active_user_count"),
        ).group_by(User.company_id).subquery()

        ticket_stats = db.query(
            Ticket.company_id.label("company_id"),
            func.sum(case((Ticket.created_at >= since_db, 1), else_=0)).label("ticket_count_30d"),
            func.sum(case((Ticket.status.notin_(("resolved", "closed")), 1), else_=0)).label("open_backlog"),
            func.sum(case((and_(
                Ticket.status.notin_(("resolved", "closed")),
                Ticket.sla_breached.is_(True),
            ), 1), else_=0)).label("open_sla_breached"),
            func.sum(case((and_(
                Ticket.status.notin_(("resolved", "closed")),
                Ticket.priority.in_(("critical", "high")),
            ), 1), else_=0)).label("high_priority_backlog"),
        ).group_by(Ticket.company_id).subquery()

        agent_stats = db.query(
            Agent.company_id.label("company_id"),
            func.count(Agent.id).label("agent_count"),
            func.sum(case((Agent.status == "active", 1), else_=0)).label("active_agent_count"),
            func.sum(Agent.tickets_resolved).label("tickets_resolved_counter"),
        ).group_by(Agent.company_id).subquery()

        integration_stats = db.query(
            Integration.company_id.label("company_id"),
            func.count(Integration.id).label("integration_count"),
        ).group_by(Integration.company_id).subquery()

        rows = base.outerjoin(
            user_stats, user_stats.c.company_id == Company.id
        ).outerjoin(
            ticket_stats, ticket_stats.c.company_id == Company.id
        ).outerjoin(
            agent_stats, agent_stats.c.company_id == Company.id
        ).outerjoin(
            integration_stats, integration_stats.c.company_id == Company.id
        ).add_columns(
            user_stats.c.user_count,
            user_stats.c.active_user_count,
            ticket_stats.c.ticket_count_30d,
            ticket_stats.c.open_backlog,
            ticket_stats.c.open_sla_breached,
            ticket_stats.c.high_priority_backlog,
            agent_stats.c.agent_count,
            agent_stats.c.active_agent_count,
            agent_stats.c.tickets_resolved_counter,
            integration_stats.c.integration_count,
        ).order_by(
            Company.created_at.desc(), Company.name.asc(), Company.id.asc()
        ).offset((page - 1) * per_page).limit(per_page).all()
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "companies")

    items = []
    for (
        company_id, company_name, industry, subscription_tier, subscription_status,
        mode, created_at, is_trial, trial_started_at, trial_ends_at, trial_tickets_used,
        users, active_users, tickets_30d, open_backlog, open_sla_breached,
        high_priority_backlog, agents, active_agents, resolved_counter, integrations,
    ) in rows:
        items.append({
            "company_id": company_id,
            "name": company_name,
            "industry": industry,
            "subscription_tier": subscription_tier,
            "subscription_status": subscription_status,
            "mode": mode,
            "created_at": created_at.isoformat() if created_at else None,
            "is_trial": bool(is_trial),
            "trial_started_at": trial_started_at.isoformat() if trial_started_at else None,
            "trial_ends_at": trial_ends_at.isoformat() if trial_ends_at else None,
            "trial_tickets_used": int(trial_tickets_used or 0),
            "users": {
                "total": int(users or 0),
                "active": int(active_users or 0),
            },
            "tickets": {
                "created_30d": int(tickets_30d or 0),
                "open_backlog": int(open_backlog or 0),
                "open_sla_breached": int(open_sla_breached or 0),
                "high_priority_backlog": int(high_priority_backlog or 0),
                "window_days": 30,
            },
            "agents": {
                "configured": int(agents or 0),
                "stored_active_status": int(active_agents or 0),
                "tickets_resolved_counter": int(resolved_counter or 0),
            },
            "integrations": {
                "stored_configuration_count": int(integrations or 0),
            },
        })

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "data_source": "companies + users + tickets + agents + integrations",
        "measurement_type": "stored_account_state_and_derived_aggregates",
        "observed_at": now.isoformat(),
        "ticket_window": {"days": 30, "from": since.isoformat(), "to": now.isoformat()},
        "summary": {
            "total_companies": int(summary_row[0] or 0),
            "active_subscription_records": int(summary_row[1] or 0),
            "trial_companies": int(summary_row[2] or 0),
        },
        "items": items,
        "total": int(total),
        "page": page,
        "per_page": per_page,
        "filters": {
            "search": search,
            "subscription_status": subscription_status,
        },
        "data_notes": {
            "subscription": "subscription_status is the stored company field; provider billing/reconciliation health is not verified here.",
            "tickets": "Ticket counts use creation timestamps and stored status/priority/SLA flags. SLA values are recorded flags, not a recalculated live breach prediction.",
            "agents": "Agent counts and tickets_resolved are stored counters, not live worker heartbeats.",
            "integrations": "Integration counts are stored configuration rows, not live connectivity checks.",
        },
        "privacy_note": "User emails, names, ticket subjects/messages, payment identifiers, secrets and tenant settings are not returned.",
        "mutations_enabled": False,
    }



def _age_seconds(value: Optional[datetime], now: datetime) -> Optional[int]:
    if value is None:
        return None
    normalized = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return max(0, int((now - normalized).total_seconds()))


def _collect_infrastructure_queue_metrics(db: Session, now: datetime) -> dict:
    """Read only queue/run status fields; never load message or error payloads."""
    pipeline_since = now - timedelta(days=7)
    queue_rows = db.query(
        JarvisMessageQueue.status,
        func.count(JarvisMessageQueue.id).label("entry_count"),
        func.sum(JarvisMessageQueue.retry_count).label("retry_total"),
    ).group_by(JarvisMessageQueue.status).order_by(JarvisMessageQueue.status.asc()).all()
    pending_oldest = db.query(
        func.min(JarvisMessageQueue.queued_at)
    ).filter(JarvisMessageQueue.status == "pending").scalar()
    processing_oldest = db.query(
        func.min(JarvisMessageQueue.processing_started_at)
    ).filter(JarvisMessageQueue.status == "processing").scalar()

    queue_counts = {
        str(status or "unknown"): int(entry_count or 0)
        for status, entry_count, _retry_total in queue_rows
    }
    total_retries = sum(int(row.retry_total or 0) for row in queue_rows)

    pipeline_rows = db.query(
        PlatformOperationRun.status,
        func.count(PlatformOperationRun.id).label("run_count"),
    ).filter(
        PlatformOperationRun.started_at >= pipeline_since,
    ).group_by(PlatformOperationRun.status).order_by(PlatformOperationRun.status.asc()).all()
    pipeline_counts = {
        str(status or "unknown"): int(run_count or 0)
        for status, run_count in pipeline_rows
    }
    pipeline_running_count, oldest_running_at = db.query(
        func.count(PlatformOperationRun.id),
        func.min(PlatformOperationRun.started_at),
    ).filter(PlatformOperationRun.status == "running").one()
    last_pipeline_run_at = db.query(
        func.max(PlatformOperationRun.started_at)
    ).scalar()

    return {
        "jarvis_message_queue": {
            "total": sum(queue_counts.values()),
            "status_counts": queue_counts,
            "pending": queue_counts.get("pending", 0),
            "processing": queue_counts.get("processing", 0),
            "completed": queue_counts.get("completed", 0),
            "failed": queue_counts.get("failed", 0),
            "retry_count_total": total_retries,
            "oldest_pending_age_seconds": _age_seconds(pending_oldest, now),
            "oldest_processing_age_seconds": _age_seconds(processing_oldest, now),
            "measurement": "durable_database_queue_rows",
        },
        "ticket_pipeline": {
            "window_days": 7,
            "run_count": sum(pipeline_counts.values()),
            "status_counts": pipeline_counts,
            "currently_running": int(pipeline_running_count or 0),
            "oldest_running_age_seconds": _age_seconds(oldest_running_at, now),
            "last_run_started_at": last_pipeline_run_at.isoformat() if last_pipeline_run_at else None,
            "measurement": "durable_platform_operation_runs",
        },
    }


async def _probe_control_room_redis() -> dict:
    started = time.perf_counter()
    try:
        from app.core.redis import get_redis

        client = await get_redis()
        response = await client.ping()
        return {
            "status": "healthy" if response else "unavailable",
            "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        }
    except Exception as exc:
        latency = round((time.perf_counter() - started) * 1000, 2)
        logger.warning(
            "control_room_redis_probe_failed error_type=%s",
            type(exc).__name__,
        )
        return {
            "status": "unavailable",
            "latency_ms": latency,
            "error_type": type(exc).__name__,
        }


async def _probe_control_room_celery() -> dict:
    try:
        from app.tasks.celery_health import celery_health_check, get_active_workers

        broker = await celery_health_check()
        broker_status = "healthy" if broker.get("status") == "healthy" else "unavailable"
        broker_latency = broker.get("latency_ms")
        if broker_status != "healthy":
            return {
                "broker_status": broker_status,
                "broker_latency_ms": broker_latency,
                "worker_status": "not_checked",
                "worker_count": None,
            }

        workers = await get_active_workers()
        worker_status = str(workers.get("status") or "unknown")
        worker_count = workers.get("worker_count")
        if worker_status == "unreachable":
            worker_status = "unavailable"
            worker_count = None
        elif worker_status not in ("healthy", "no_workers"):
            worker_status = "unknown"
            worker_count = None
        return {
            "broker_status": broker_status,
            "broker_latency_ms": broker_latency,
            "worker_status": worker_status,
            "worker_count": int(worker_count) if worker_count is not None else None,
        }
    except Exception as exc:
        logger.warning(
            "control_room_celery_probe_failed error_type=%s",
            type(exc).__name__,
        )
        return {
            "broker_status": "unavailable",
            "broker_latency_ms": None,
            "worker_status": "unavailable",
            "worker_count": None,
            "error_type": type(exc).__name__,
        }


@router.get("/infrastructure", summary="Owner-only infrastructure probes and durable queue metrics")
async def get_control_room_infrastructure(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
) -> dict:
    """Return live point-in-time probes and durable queue counters, not uptime estimates."""
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)

    database_probe = {
        "status": "unavailable",
        "latency_ms": None,
        "reason": "platform_reader_not_configured_or_unavailable",
    }
    queue_metrics = None
    queue_unavailable_reason = "platform_reader_not_configured_or_unavailable"
    if db is not None:
        database_started = time.perf_counter()
        try:
            db.execute(text("SELECT 1"))
            database_probe = {
                "status": "healthy",
                "latency_ms": round((time.perf_counter() - database_started) * 1000, 2),
            }
        except (SQLAlchemyError, RuntimeError) as exc:
            logger.warning(
                "control_room_database_probe_failed error_type=%s",
                type(exc).__name__,
            )
            database_probe = {
                "status": "unavailable",
                "latency_ms": round((time.perf_counter() - database_started) * 1000, 2),
                "error_type": type(exc).__name__,
            }
            try:
                db.rollback()
            except Exception:
                pass

        if database_probe["status"] == "healthy":
            try:
                queue_metrics = _collect_infrastructure_queue_metrics(db, now)
                queue_unavailable_reason = None
            except (SQLAlchemyError, RuntimeError) as exc:
                logger.warning(
                    "control_room_queue_metrics_failed error_type=%s",
                    type(exc).__name__,
                )
                queue_unavailable_reason = "durable_queue_query_unavailable"
                try:
                    db.rollback()
                except Exception:
                    pass

    redis_probe = await _probe_control_room_redis()
    celery_probe = await _probe_control_room_celery()
    queue_status = "available" if queue_metrics is not None else "unavailable"

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available" if database_probe["status"] == "healthy" else "partial",
        "data_source": "database SELECT 1 + Redis PING + Celery broker/worker inspect + jarvis_message_queue + platform_operation_runs",
        "observed_at": now.isoformat(),
        "service_probes": {
            "database_reader": database_probe,
            "redis": redis_probe,
            "celery": celery_probe,
        },
        "queue_metrics": {
            "status": queue_status,
            "data": queue_metrics,
            "unavailable_reason": queue_unavailable_reason,
        },
        "limitations": {
            "uptime_history": "not_instrumented; probes are point-in-time observations only",
            "host_resources": "CPU, memory, disk and container restart history are not instrumented here",
            "dead_letter_queue": "not included until a durable DLQ schema and least-privilege reader grant are verified",
            "celery_queue_depth": "worker discovery is shown, but per-task queue depth is not claimed from worker count",
        },
        "privacy_note": "Message bodies, responses, user/session IDs, error payloads, queue arguments and worker task arguments are not returned.",
        "mutations_enabled": False,
    }





@router.get("/incidents", summary="Owner-only pipeline incident and failure investigation")
def get_control_room_incidents(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
    status: str = Query("all", max_length=24),
    company: Optional[str] = Query(None, max_length=255),
    error_code: Optional[str] = Query(None, max_length=80),
    days: int = Query(30, ge=1, le=365),
) -> dict:
    """List durable failed/degraded/escalated pipeline attempts with redacted failure metadata."""
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(
            response, None, "incidents",
            "platform_reader_not_configured_or_unavailable",
        )

    allowed_statuses = {"all", "failed", "degraded", "escalated"}
    status_value = (status or "all").strip().lower()
    if status_value not in allowed_statuses:
        raise HTTPException(status_code=422, detail="Unsupported incident status")

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    since_db = since.replace(tzinfo=None)
    try:
        base = db.query(
            PlatformOperationRun,
            Company.name.label("company_name"),
        ).join(
            Company, Company.id == PlatformOperationRun.company_id
        ).filter(
            PlatformOperationRun.status.in_(("failed", "degraded", "escalated")),
            PlatformOperationRun.started_at >= since_db,
        )
        if status_value != "all":
            base = base.filter(PlatformOperationRun.status == status_value)
        if company and company.strip():
            search_value = company.strip()
            escaped = search_value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            base = base.filter(or_(
                Company.id == search_value,
                Company.name.ilike(f"%{escaped}%", escape="\\"),
            ))
        if error_code and error_code.strip():
            failed_runs = db.query(PlatformOperationEvent.run_id).filter(
                PlatformOperationEvent.error_code == error_code.strip()
            )
            base = base.filter(PlatformOperationRun.id.in_(failed_runs))

        total = base.count()
        rows = base.order_by(
            PlatformOperationRun.started_at.desc(),
            PlatformOperationRun.id.asc(),
        ).offset((page - 1) * per_page).limit(per_page).all()

        summary_rows = db.query(
            PlatformOperationRun.status,
            func.count(PlatformOperationRun.id),
        ).filter(
            PlatformOperationRun.status.in_(("failed", "degraded", "escalated")),
            PlatformOperationRun.started_at >= since_db,
        ).group_by(PlatformOperationRun.status).all()

        run_ids = [run.id for run, _company_name in rows]
        event_by_run: dict[str, dict] = {}
        if run_ids:
            event_rows = db.query(
                PlatformOperationEvent.run_id,
                PlatformOperationEvent.event_type,
                PlatformOperationEvent.component_name,
                PlatformOperationEvent.stage_name,
                PlatformOperationEvent.error_code,
                PlatformOperationEvent.redacted_error_summary,
                PlatformOperationEvent.created_at,
            ).filter(
                PlatformOperationEvent.run_id.in_(run_ids),
                PlatformOperationEvent.error_code.isnot(None),
            ).order_by(
                PlatformOperationEvent.created_at.desc(),
                PlatformOperationEvent.id.asc(),
            ).all()
            for event in event_rows:
                event_by_run.setdefault(event.run_id, {
                    "event_type": event.event_type,
                    "component": event.component_name,
                    "stage": event.stage_name,
                    "error_code": event.error_code,
                    "redacted_summary": event.redacted_error_summary,
                    "recorded_at": event.created_at.isoformat() if event.created_at else None,
                })
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "incidents")

    status_counts = {str(name): int(count or 0) for name, count in summary_rows}
    items = []
    for run, company_name in rows:
        items.append({
            "run_id": run.id,
            "trace_id": run.trace_id,
            "company_id": run.company_id,
            "company_name": company_name,
            "ticket_id": run.ticket_id,
            "channel": run.channel,
            "pipeline_version": run.pipeline_version,
            "status": run.status,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "duration_ms": run.duration_ms,
            "delivery_status": run.delivery_status,
            "crm_push_status": run.crm_push_status,
            "latest_redacted_failure": event_by_run.get(run.id),
        })

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "data_source": "platform_operation_runs + platform_operation_events",
        "measurement_type": "durable_pipeline_exception_records",
        "observed_at": now.isoformat(),
        "window": {"days": days, "from": since.isoformat(), "to": now.isoformat()},
        "summary": {
            "failed": status_counts.get("failed", 0),
            "degraded": status_counts.get("degraded", 0),
            "escalated": status_counts.get("escalated", 0),
            "total_exceptions": sum(status_counts.values()),
        },
        "items": items,
        "total": int(total),
        "page": page,
        "per_page": per_page,
        "filters": {
            "status": status_value,
            "company": company.strip() if company else None,
            "error_code": error_code.strip() if error_code else None,
        },
        "recovery_note": (
            "This screen is read-only. The legacy DLQ retry endpoint is a retry marker, "
            "not graph re-execution. No replay action is exposed until idempotency, "
            "downstream side effects and post-replay delivery/CRM verification are proven."
        ),
        "coverage_note": (
            "This view lists failed, degraded and escalated records in the durable ticket "
            "pipeline ledger. It is not a complete incident-management system and does not "
            "claim to include every provider outage, queue failure or external integration incident."
        ),
        "privacy_note": (
            "Only redacted error codes/summaries and operational identifiers are returned. "
            "Customer messages, prompts, tool inputs and raw exception payloads are excluded."
        ),
        "mutations_enabled": False,
    }


@router.get("/audit", summary="Owner-only tenant audit-trail investigation")
def get_control_room_audit(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
    days: int = Query(30, ge=1, le=365),
    action: Optional[str] = Query(None, max_length=100),
    actor_type: Optional[str] = Query(None, max_length=50),
    resource_type: Optional[str] = Query(None, max_length=100),
) -> dict:
    """Read audit action metadata; never query before/after values or network details."""
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(
            response, None, "audit",
            "platform_reader_not_configured_or_unavailable",
        )

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    since_db = since.replace(tzinfo=None)
    try:
        base = db.query(
            AuditTrail.id.label("event_id"),
            AuditTrail.company_id.label("company_id"),
            Company.name.label("company_name"),
            AuditTrail.actor_id.label("actor_id"),
            AuditTrail.actor_type.label("actor_type"),
            AuditTrail.action.label("action"),
            AuditTrail.resource_type.label("resource_type"),
            AuditTrail.resource_id.label("resource_id"),
            AuditTrail.created_at.label("created_at"),
        ).join(
            Company, Company.id == AuditTrail.company_id
        ).filter(AuditTrail.created_at >= since_db)

        if action and action.strip():
            base = base.filter(AuditTrail.action == action.strip())
        if actor_type and actor_type.strip():
            base = base.filter(AuditTrail.actor_type == actor_type.strip())
        if resource_type and resource_type.strip():
            base = base.filter(AuditTrail.resource_type == resource_type.strip())

        total = base.count()
        rows = base.order_by(
            AuditTrail.created_at.desc(),
            AuditTrail.id.asc(),
        ).offset((page - 1) * per_page).limit(per_page).all()

        action_rows = db.query(
            AuditTrail.action,
            func.count(AuditTrail.id),
        ).filter(
            AuditTrail.created_at >= since_db,
        ).group_by(AuditTrail.action).order_by(
            func.count(AuditTrail.id).desc(),
            AuditTrail.action.asc(),
        ).limit(12).all()
        summary_row = db.query(
            func.count(AuditTrail.id),
            func.count(func.distinct(AuditTrail.actor_id)),
            func.count(func.distinct(AuditTrail.company_id)),
        ).filter(AuditTrail.created_at >= since_db).one()
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "audit")

    items = [{
        "event_id": row.event_id,
        "company_id": row.company_id,
        "company_name": row.company_name,
        "actor_id": row.actor_id,
        "actor_type": row.actor_type,
        "action": row.action,
        "resource_type": row.resource_type,
        "resource_id": row.resource_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    } for row in rows]

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "data_source": "audit_trail",
        "measurement_type": "stored_tenant_audit_metadata",
        "observed_at": now.isoformat(),
        "window": {"days": days, "from": since.isoformat(), "to": now.isoformat()},
        "summary": {
            "events": int(summary_row[0] or 0),
            "distinct_actors": int(summary_row[1] or 0),
            "companies_with_events": int(summary_row[2] or 0),
        },
        "action_counts": [
            {"action": str(name or "unknown"), "count": int(count or 0)}
            for name, count in action_rows
        ],
        "items": items,
        "total": int(total),
        "page": page,
        "per_page": per_page,
        "coverage_note": (
            "These are existing tenant-scoped audit_trail entries. Platform-wide owner actions, "
            "Control Room reads/exports and failed cross-company access attempts are not yet "
            "written to a separate platform-scope immutable audit ledger."
        ),
        "privacy_note": (
            "Actor IDs are shown without user names/emails. Audit old_value/new_value, IP "
            "addresses and user-agent strings are not selected or returned."
        ),
        "mutations_enabled": False,
    }


@router.get("/usage", summary="Owner-only metered usage and verified cost coverage")
def get_control_room_usage(
    response: Response,
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
    days: int = Query(30, ge=1, le=365),
) -> dict:
    """Aggregate daily metering and recorded model samples; never infer provider cost."""
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(
            response, None, "usage",
            "platform_reader_not_configured_or_unavailable",
        )

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    since_db = since.replace(tzinfo=None)
    since_date = since.date()
    try:
        usage_summary = db.query(
            func.count(UsageRecord.id),
            func.count(func.distinct(UsageRecord.company_id)),
            func.sum(UsageRecord.tickets_used),
            func.sum(UsageRecord.voice_minutes_used),
        ).filter(UsageRecord.record_date >= since_date).one()

        usage_rows = db.query(
            UsageRecord.company_id.label("company_id"),
            Company.name.label("company_name"),
            func.count(UsageRecord.id).label("daily_record_count"),
            func.sum(UsageRecord.tickets_used).label("tickets_used"),
            func.sum(UsageRecord.voice_minutes_used).label("voice_minutes_used"),
            func.max(UsageRecord.record_date).label("last_record_date"),
        ).join(
            Company, Company.id == UsageRecord.company_id
        ).filter(
            UsageRecord.record_date >= since_date,
        ).group_by(
            UsageRecord.company_id, Company.name,
        ).order_by(
            func.sum(UsageRecord.tickets_used).desc(),
            Company.name.asc(),
        ).offset((page - 1) * per_page).limit(per_page).all()

        model_summary = db.query(
            func.count(ModelUsageLog.id),
            func.count(func.distinct(ModelUsageLog.company_id)),
            func.sum(ModelUsageLog.input_tokens),
            func.sum(ModelUsageLog.output_tokens),
        ).filter(ModelUsageLog.created_at >= since_db).one()

        model_rows = db.query(
            ModelUsageLog.provider_name,
            ModelUsageLog.model_name,
            ModelUsageLog.status,
            func.count(ModelUsageLog.id).label("recorded_calls"),
            func.sum(ModelUsageLog.input_tokens).label("input_tokens"),
            func.sum(ModelUsageLog.output_tokens).label("output_tokens"),
            func.avg(ModelUsageLog.latency_ms).label("average_latency_ms"),
            func.max(ModelUsageLog.created_at).label("last_recorded_at"),
        ).filter(
            ModelUsageLog.created_at >= since_db,
        ).group_by(
            ModelUsageLog.provider_name,
            ModelUsageLog.model_name,
            ModelUsageLog.status,
        ).order_by(
            ModelUsageLog.provider_name.asc(),
            ModelUsageLog.model_name.asc(),
            ModelUsageLog.status.asc(),
        ).all()

        transaction_rows = db.query(
            Transaction.currency,
            Transaction.status,
            Transaction.transaction_type,
            func.count(Transaction.id).label("record_count"),
            func.sum(Transaction.amount).label("recorded_amount"),
        ).filter(
            Transaction.created_at >= since_db,
        ).group_by(
            Transaction.currency,
            Transaction.status,
            Transaction.transaction_type,
        ).order_by(
            Transaction.currency.asc(),
            Transaction.status.asc(),
            Transaction.transaction_type.asc(),
        ).all()

    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "usage")

    usage_total = {
        "daily_record_count": int(usage_summary[0] or 0),
        "companies_reporting_usage": int(usage_summary[1] or 0),
        "tickets_used": int(usage_summary[2] or 0),
        "voice_minutes_used": str(usage_summary[3] or 0),
    }
    model_total = {
        "recorded_calls": int(model_summary[0] or 0),
        "companies_with_recorded_calls": int(model_summary[1] or 0),
        "stored_input_tokens": int(model_summary[2] or 0),
        "stored_output_tokens": int(model_summary[3] or 0),
    }
    companies = [{
        "company_id": row.company_id,
        "company_name": row.company_name,
        "daily_record_count": int(row.daily_record_count or 0),
        "tickets_used": int(row.tickets_used or 0),
        "voice_minutes_used": str(row.voice_minutes_used or 0),
        "last_record_date": row.last_record_date.isoformat() if row.last_record_date else None,
    } for row in usage_rows]
    models = [{
        "provider_name": row.provider_name,
        "model_name": row.model_name,
        "status": row.status,
        "recorded_calls": int(row.recorded_calls or 0),
        "stored_input_tokens": int(row.input_tokens or 0),
        "stored_output_tokens": int(row.output_tokens or 0),
        "average_latency_ms": round(float(row.average_latency_ms), 2) if row.average_latency_ms is not None else None,
        "last_recorded_at": row.last_recorded_at.isoformat() if row.last_recorded_at else None,
    } for row in model_rows]
    transactions = [{
        "currency": row.currency or "unknown",
        "status": row.status or "unknown",
        "transaction_type": row.transaction_type or "unknown",
        "record_count": int(row.record_count or 0),
        "recorded_amount": str(row.recorded_amount or 0),
    } for row in transaction_rows]

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "data_source": "usage_records + model_usage_logs + transactions",
        "measurement_type": "stored_metered_usage_and_recorded_billing_ledger",
        "observed_at": now.isoformat(),
        "window": {"days": days, "from": since.isoformat(), "to": now.isoformat()},
        "summary": {
            "daily_usage_records": usage_total["daily_record_count"],
            "companies_reporting_usage": usage_total["companies_reporting_usage"],
            "tickets_used": usage_total["tickets_used"],
            "voice_minutes_used": usage_total["voice_minutes_used"],
            "recorded_model_calls": model_total["recorded_calls"],
            "companies_with_recorded_model_calls": model_total["companies_with_recorded_calls"],
            "stored_input_tokens": model_total["stored_input_tokens"],
            "stored_output_tokens": model_total["stored_output_tokens"],
            "transaction_records": sum(item["record_count"] for item in transactions),
        },
        "companies": companies,
        "company_total": usage_total["companies_reporting_usage"],
        "page": page,
        "per_page": per_page,
        "model_usage": models,
        "transactions_by_currency_status_type": transactions,
        "cost_coverage": {
            "status": "unknown",
            "note": (
                "No verified provider/model price history, cache billing units or complete "
                "provider-reported token provenance is stored. Model cost, platform margin "
                "and cost per ticket are unknown and are not estimated."
            ),
        },
        "measurement_notes": {
            "usage_records": "tickets_used and voice_minutes_used are sums of stored daily metering records; they can differ from ticket.created_at counts.",
            "model_usage_logs": "Rows are recorded samples, not proof every model call was captured. Token provenance is not encoded by the current schema.",
            "transactions": "Amounts are stored billing transactions grouped by currency/status/type. They are not platform AI cost or a calculation of revenue/margin.",
        },
        "privacy_note": "No user identity, customer content, ticket subjects, model prompts/completions, payment IDs or credentials are queried or returned.",
        "mutations_enabled": False,
    }



@router.get("/configuration", summary="Owner-only platform configuration inventory")
def get_control_room_configuration(
    response: Response,
    user: User = Depends(require_control_room_owner),
) -> dict:
    """Show safe configuration declarations and process-local routing observations, never secret values."""
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    settings_status = "unavailable"
    declared_settings: dict = {}
    secret_presence: dict = {}
    provider_credentials: dict = {}
    settings_error_type = None

    try:
        from app.config import get_settings

        settings = get_settings()
        settings_status = "available"
        safe_fields = (
            "ENVIRONMENT", "APP_VERSION", "DEBUG",
            "LLM_PRIMARY_PROVIDER", "LLM_FALLBACK_PROVIDER",
            "AI_LIGHT_MODEL", "AI_MEDIUM_MODEL", "AI_HEAVY_MODEL", "AI_FAILOVER_MODEL",
            "QA_ENABLED", "QA_OFFICER_MODEL", "QA_OFFICER_ESCALATION_MODEL", "QA_OFFICER_DAILY_CAP",
            "GHOSTWRITER_ENABLED", "GHOSTWRITER_MODEL", "GHOSTWRITER_DAILY_CAP",
            "STORAGE_BACKEND", "RAZORPAY_TEST_MODE",
        )
        declared_settings = {
            name.lower(): getattr(settings, name)
            for name in safe_fields if hasattr(settings, name)
        }
        secret_fields = {
            "application_signing_key": "SECRET_KEY",
            "jwt_signing_key": "JWT_SECRET_KEY",
            "data_encryption_key": "DATA_ENCRYPTION_KEY",
            "mcp_auth_token": "MCP_AUTH_TOKEN",
            "superglue_auth_token": "SUPERGLUE_AUTH_TOKEN",
            "database_url": "DATABASE_URL",
            "control_room_reader_url": None,
            "redis_url": "REDIS_URL",
        }
        secret_presence = {
            label: bool(
                os.getenv("SHOBH_CONTROL_ROOM_DATABASE_URL")
                if setting_name is None
                else getattr(settings, setting_name, None)
            )
            for label, setting_name in secret_fields.items()
        }
        provider_credentials = {
            "groq": bool(getattr(settings, "GROQ_API_KEY", "")),
            "mistral": bool(getattr(settings, "MISTRAL_API_KEY", "")),
            "nvidia": bool(getattr(settings, "NVIDIA_API_KEY", "")),
            "google": bool(getattr(settings, "GOOGLE_AI_API_KEY", "")),
            "cerebras": bool(getattr(settings, "CEREBRAS_API_KEY", "")),
            "ai21": bool(getattr(settings, "AI21_API_KEY", "")),
        }
    except Exception as exc:
        settings_error_type = type(exc).__name__
        logger.warning(
            "control_room_configuration_settings_unavailable error_type=%s",
            settings_error_type,
        )

    registry_status = "unavailable"
    model_candidates: list[dict] = []
    try:
        from app.core.smart_router import MODEL_REGISTRY

        model_candidates = [{
            "registry_key": key,
            "provider": config.provider.value,
            "model_id": config.model_id,
            "display_name": config.display_name,
            "tier": config.tier.value,
            "priority": int(config.priority),
            "context_window": int(config.context_window),
        } for key, config in sorted(
            MODEL_REGISTRY.items(),
            key=lambda item: (
                item[1].tier.value,
                item[1].priority,
                item[1].provider.value,
                item[1].model_id,
            ),
        )]
        registry_status = "available"
    except Exception as exc:
        logger.warning(
            "control_room_configuration_model_registry_unavailable error_type=%s",
            type(exc).__name__,
        )

    process_pool_status = "unavailable"
    process_provider_health: list[dict] = []
    try:
        from app.core.parwa_pipeline.llm_client import get_provider_pool

        raw_status = get_provider_pool().get_status()
        process_provider_health = [{
            "provider": provider,
            "available_in_this_process": bool(values.get("available", False)),
            "cooldown_seconds_left": float(values.get("cooldown_seconds_left", 0) or 0),
            "recorded_calls": int(values.get("total_calls", 0) or 0),
            "successes": int(values.get("successes", 0) or 0),
            "failures": int(values.get("failures", 0) or 0),
        } for provider, values in sorted(raw_status.items())]
        process_pool_status = "observed" if process_provider_health else "no_activity_observed"
    except Exception as exc:
        logger.warning(
            "control_room_configuration_provider_pool_unavailable error_type=%s",
            type(exc).__name__,
        )

    components_available = sum((
        settings_status == "available",
        registry_status == "available",
    ))
    telemetry_status = "available" if components_available == 2 else (
        "partial" if components_available else "unavailable"
    )
    return {
        "access_scope": "platform_owner",
        "telemetry_status": telemetry_status,
        "observed_at": now.isoformat(),
        "data_source": "validated_settings + smart_router.MODEL_REGISTRY + current_worker_provider_pool",
        "measurement_type": "safe_configuration_inventory_and_worker_process_snapshot",
        "application": {
            "status": settings_status,
            "declared_settings": declared_settings if settings_status == "available" else None,
            "secret_presence": secret_presence if settings_status == "available" else None,
            "provider_credential_presence": provider_credentials if settings_status == "available" else None,
            "error_type": settings_error_type,
        },
        "model_registry": {
            "status": registry_status,
            "candidate_count": len(model_candidates) if registry_status == "available" else None,
            "candidates": model_candidates if registry_status == "available" else None,
        },
        "provider_pool": {
            "scope": "this_backend_worker_process_only",
            "status": process_pool_status,
            "providers": process_provider_health,
        },
        "configuration_change_control": {
            "status": "not_implemented",
            "note": (
                "There is no durable platform configuration-version store or deploy/validate/"
                "preview/apply/rollback workflow yet. Environment secrets and deployment "
                "settings must remain in the deployment secret manager."
            ),
        },
        "effective_routing_note": (
            "Settings values are declared application configuration, the Smart Router "
            "registry is a candidate catalogue, and provider-pool counters are local to this "
            "worker. These sources are not treated as one authoritative effective route. "
            "Per-request chosen provider/model and durable circuit transitions are not yet "
            "fully correlated across workers."
        ),
        "privacy_note": (
            "Secret values, database/Redis URLs, API keys, tokens, endpoints, prompts, "
            "completions and raw provider error messages are never returned."
        ),
        "mutations_enabled": False,
    }


@router.get("/insights", summary="Owner-only durable platform insights")
def get_control_room_insights(
    response: Response,
    days: int = Query(7, ge=1, le=90),
    user: User = Depends(require_control_room_owner),
    db: Optional[Session] = Depends(get_control_room_db),
) -> dict:
    """Aggregate durable operational models without reading customer content or secrets."""
    response.headers["Cache-Control"] = "no-store"
    if db is None:
        return _ledger_unavailable(
            response, None, "insights",
            "platform_reader_not_configured_or_unavailable",
        )

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    since_naive = since.replace(tzinfo=None)
    try:
        usage_sample_count = db.query(func.count(ModelUsageLog.id)).filter(
            ModelUsageLog.created_at >= since_naive,
        ).scalar() or 0
        usage_rows = db.query(
            ModelUsageLog.provider_name,
            ModelUsageLog.model_name,
            ModelUsageLog.status,
            func.count(ModelUsageLog.id).label("requests"),
            func.sum(ModelUsageLog.input_tokens).label("input_tokens"),
            func.sum(ModelUsageLog.output_tokens).label("output_tokens"),
            func.avg(ModelUsageLog.latency_ms).label("average_latency_ms"),
        ).filter(
            ModelUsageLog.created_at >= since_naive,
        ).group_by(
            ModelUsageLog.provider_name, ModelUsageLog.model_name, ModelUsageLog.status,
        ).order_by(
            func.count(ModelUsageLog.id).desc(),
        ).limit(50).all()

        qa_row = db.query(
            func.count(QAScore.id),
            func.avg(QAScore.accuracy),
            func.avg(QAScore.tone),
            func.avg(QAScore.completeness),
            func.avg(QAScore.overall),
        ).filter(QAScore.created_at >= since_naive).one()

        agent_rows = db.query(
            Agent.variant,
            Agent.status,
            func.count(Agent.id).label("agents"),
            func.sum(Agent.capacity_used).label("capacity_used"),
            func.sum(Agent.capacity_max).label("capacity_max"),
            func.sum(Agent.tickets_resolved).label("tickets_resolved"),
        ).group_by(Agent.variant, Agent.status).order_by(
            Agent.variant, Agent.status,
        ).all()

        integration_rows = db.query(
            Integration.integration_type,
            Integration.status,
            func.count(Integration.id).label("integrations"),
            func.max(Integration.last_sync).label("last_sync"),
            func.max(Integration.updated_at).label("last_updated"),
        ).group_by(
            Integration.integration_type, Integration.status,
        ).order_by(
            Integration.integration_type, Integration.status,
        ).all()

        audit_rows = db.query(
            AuditTrail.id,
            AuditTrail.company_id,
            Company.name,
            AuditTrail.actor_id,
            AuditTrail.actor_type,
            AuditTrail.action,
            AuditTrail.resource_type,
            AuditTrail.resource_id,
            AuditTrail.created_at,
        ).join(
            Company, Company.id == AuditTrail.company_id,
        ).order_by(
            AuditTrail.created_at.desc(),
        ).limit(25).all()

        transaction_rows = db.query(
            Transaction.currency,
            Transaction.status,
            Transaction.transaction_type,
            func.count(Transaction.id).label("transactions"),
            func.sum(Transaction.amount).label("recorded_amount"),
        ).filter(
            Transaction.created_at >= since_naive,
        ).group_by(
            Transaction.currency,
            Transaction.status,
            Transaction.transaction_type,
        ).order_by(
            Transaction.currency,
            Transaction.status,
            Transaction.transaction_type,
        ).all()
    except (SQLAlchemyError, RuntimeError):
        return _ledger_unavailable(response, db, "insights")

    return {
        "access_scope": "platform_owner",
        "telemetry_status": "available",
        "observed_at": now.isoformat(),
        "window": {"days": days, "from": since.isoformat(), "to": now.isoformat()},
        "data_sources": {
            "model_usage": "model_usage_logs",
            "quality": "qa_scores",
            "agents": "agents",
            "integrations": "integrations",
            "audit": "audit_trail + companies",
            "billing": "transactions",
        },
        "model_usage": {
            "measurement": "durable",
            "items": [{
                "provider": row.provider_name,
                "model": row.model_name,
                "requests": int(row.requests or 0),
                "status": row.status,
                "input_tokens": int(row.input_tokens or 0),
                "output_tokens": int(row.output_tokens or 0),
                "average_latency_ms": float(row.average_latency_ms) if row.average_latency_ms is not None else None,
            } for row in usage_rows],
            "sample_count": int(usage_sample_count),
            "group_limit": 50,
            "groups_returned": len(usage_rows),
            "truncated": len(usage_rows) == 50,
        },
        "quality": {
            "measurement": "durable",
            "sample_count": int(qa_row[0] or 0),
            "average_scores": {
                "accuracy": float(qa_row[1]) if qa_row[1] is not None else None,
                "tone": float(qa_row[2]) if qa_row[2] is not None else None,
                "completeness": float(qa_row[3]) if qa_row[3] is not None else None,
                "overall": float(qa_row[4]) if qa_row[4] is not None else None,
            },
            "scoring_method": "not specified by stored qa_scores schema; do not interpret as verified factual accuracy",
        },
        "agents": {
            "measurement": "durable configuration and counters; not a health heartbeat",
            "items": [{
                "variant": row.variant,
                "configured_status": row.status,
                "agent_count": int(row.agents or 0),
                "capacity_used": int(row.capacity_used or 0),
                "capacity_max": int(row.capacity_max or 0),
                "tickets_resolved_counter": int(row.tickets_resolved or 0),
            } for row in agent_rows],
            "health_status": "not_instrumented",
        },
        "integrations": {
            "measurement": "stored configuration status; not a live connection probe",
            "items": [{
                "type": row.integration_type,
                "stored_status": row.status,
                "count": int(row.integrations or 0),
                "last_sync_recorded_at": row.last_sync.isoformat() if row.last_sync else None,
                "last_configuration_update": row.last_updated.isoformat() if row.last_updated else None,
            } for row in integration_rows],
        },
        "audit": {
            "measurement": "durable",
            "items": [{
                "id": row.id,
                "company_id": row.company_id,
                "company_name": row.name,
                "actor_id": row.actor_id,
                "actor_type": row.actor_type,
                "action": row.action,
                "resource_type": row.resource_type,
                "resource_id": row.resource_id,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            } for row in audit_rows],
            "sample_count": len(audit_rows),
            "limit": 25,
            "note": "Only identifiers and action metadata are read; values, IP addresses and user-agent strings are excluded.",
        },
        "billing": {
            "measurement": "recorded transaction ledger, grouped by currency and status",
            "items": [{
                "currency": row.currency,
                "status": row.status,
                "transaction_type": row.transaction_type,
                "transaction_count": int(row.transactions or 0),
                "recorded_amount": str(row.recorded_amount) if row.recorded_amount is not None else None,
            } for row in transaction_rows],
            "revenue_or_margin": "not_calculated; ledger categories and cost basis are insufficient",
        },
        "provider_availability": {
            "status": "not_instrumented",
            "note": "Usage rows and configured providers do not prove real-time provider availability.",
        },
        "ai_costs": {
            "status": "not_instrumented",
            "note": "The durable model usage table has no authoritative unit-price or provider-reported cost field.",
        },
        "durable_incidents": {
            "status": "not_instrumented",
            "note": "The existing incident service stores state in memory/company metadata; no durable platform incident table is registered.",
        },
    }

