"""Durable, tenant-isolated operations ledger for the SHOBH Control Room."""
from datetime import datetime, timezone
import uuid
from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from database.base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PlatformOperationRun(Base):
    """One row per execution attempt of a support-ticket pipeline."""
    __tablename__ = "platform_operation_runs"

    id = Column(String(36), primary_key=True, default=_uuid)
    trace_id = Column(String(36), nullable=False)
    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    ticket_id = Column(String(36), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    channel = Column(String(50), nullable=False, default="unknown")
    variant_tier = Column(String(100))
    pipeline_version = Column(String(50), nullable=False, default="v2")
    selected_agent_id = Column(String(36))
    status = Column(String(24), nullable=False, default="running", index=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    completed_at = Column(DateTime(timezone=True))
    duration_ms = Column(Integer)
    retry_of_run_id = Column(String(36), ForeignKey("platform_operation_runs.id", ondelete="SET NULL"))
    final_ticket_status = Column(String(50))
    delivery_status = Column(String(50))
    crm_push_status = Column(String(50))
    safe_summary_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)

    __table_args__ = (
        UniqueConstraint("trace_id", name="uq_platform_operation_runs_trace_id"),
        Index("ix_platform_operation_runs_company_started", "company_id", "started_at"),
        Index("ix_platform_operation_runs_status_started", "status", "started_at"),
        Index("ix_platform_operation_runs_ticket_started", "ticket_id", "started_at"),
    )


class PlatformOperationEvent(Base):
    """Append-only, redacted event timeline for one pipeline attempt."""
    __tablename__ = "platform_operation_events"

    id = Column(String(36), primary_key=True, default=_uuid)
    run_id = Column(String(36), ForeignKey("platform_operation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    trace_id = Column(String(36), nullable=False, index=True)
    company_id = Column(String(36), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True)
    ticket_id = Column(String(36), ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(64), nullable=False)
    component_type = Column(String(40), nullable=False, default="pipeline")
    component_name = Column(String(120), nullable=False)
    stage_name = Column(String(120))
    provider = Column(String(80))
    model = Column(String(120))
    tool = Column(String(120))
    attempt_number = Column(Integer, nullable=False, default=1)
    status = Column(String(24), nullable=False)
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    duration_ms = Column(Integer)
    error_code = Column(String(80))
    redacted_error_summary = Column(String(300))
    safe_metadata_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)

    __table_args__ = (
        Index("ix_platform_operation_events_run_created", "run_id", "created_at"),
        Index("ix_platform_operation_events_company_created", "company_id", "created_at"),
        Index("ix_platform_operation_events_error_code", "error_code"),
    )
