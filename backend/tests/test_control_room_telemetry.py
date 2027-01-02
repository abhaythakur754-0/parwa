from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database.base import Base
from database.models.control_room import PlatformOperationEvent, PlatformOperationRun
from app.services import control_room_telemetry as telemetry


def _session_factory():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine, tables=[PlatformOperationRun.__table__, PlatformOperationEvent.__table__])
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False), engine


def test_safe_metadata_drops_customer_content_and_secrets():
    safe_json, safe = telemetry._safe_metadata({
        "node_name": "node_4", "duration_ms": 120, "provider_name": "groq",
        "verified_agent_id": "agent-123",
        "query": "customer asked for a refund", "prompt": "secret prompt", "api_key": "never store",
    })
    assert "node_4" in safe_json and safe["provider_name"] == "groq"
    assert "customer asked" not in safe_json
    assert "secret prompt" not in safe_json and "never store" not in safe_json
    assert safe["verified_agent_id"] == "agent-123"


def test_run_event_and_completion_are_durable_and_linked(monkeypatch):
    factory, engine = _session_factory()
    monkeypatch.setattr("database.base.SessionLocal", factory)
    try:
        run = telemetry.start_operation_run(company_id="company-1", ticket_id="ticket-1", channel="email")
        assert run and run["run_id"] and run["trace_id"]
        now = datetime.now(timezone.utc)
        assert telemetry.record_operation_event(
            run_id=run["run_id"], trace_id=run["trace_id"],
            company_id="company-1", ticket_id="ticket-1",
            event_type="stage.completed", component_type="graph_node",
            component_name="node_1", stage_name="node_1", status="completed",
            started_at=now, completed_at=now, duration_ms=0,
            safe_metadata={"node_name": "node_1", "duration_ms": 0, "verified_agent_id": "agent-123"},
        )
        assert telemetry.finish_operation_run(
            run_id=run["run_id"], trace_id=run["trace_id"],
            company_id="company-1", ticket_id="ticket-1",
            status="completed", final_ticket_status="resolved",
            delivery_status="sent", crm_push_status="skipped_no_crm",
            safe_summary={"quality_score": 0.91, "quality_passed": True},
        )
        with factory() as db:
            persisted = db.query(PlatformOperationRun).filter_by(id=run["run_id"]).one()
            events = db.query(PlatformOperationEvent).filter_by(run_id=run["run_id"]).all()
            assert persisted.status == "completed"
            assert persisted.selected_agent_id == "agent-123"
            assert persisted.final_ticket_status == "resolved"
            assert persisted.delivery_status == "sent"
            assert persisted.crm_push_status == "skipped_no_crm"
            assert len(events) == 3
            assert {e.event_type for e in events} == {"run.started", "stage.completed", "run.completed"}
    finally:
        engine.dispose()
