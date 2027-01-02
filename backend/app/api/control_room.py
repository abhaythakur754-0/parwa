"""Private, owner-only SHOBH Control Room API."""
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import FrozenSet, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import case, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import require_platform_admin
from app.exceptions import AuthorizationError, NotFoundError
from app.core.control_room_db import get_control_room_db
from database.models.control_room import PlatformOperationEvent, PlatformOperationRun
from database.models.core import Agent, Company, User
from database.models.variant_engine import AIAgentAssignment
from database.models.ai_pipeline import ModelUsageLog
from database.models.analytics import QAScore
from database.models.billing import Transaction
from database.models.integration import AuditTrail, Integration
from database.models.tickets import Ticket

logger = logging.getLogger("parwa.control_room.api")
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
        "run": "platform_operation_runs + platform_operation_events",
        "insights": "model_usage_logs, qa_scores, agents, integrations, audit_trail, transactions",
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
    if operation == "operations":
        return {**base, "items": None, "total": None, "page": None, "per_page": None}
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

