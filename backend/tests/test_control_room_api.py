from datetime import datetime, timezone
import json
from types import SimpleNamespace

import pytest
from fastapi import Response

from app.api.control_room import _ledger_unavailable


class FakeDB:
    def __init__(self):
        self.rolled_back = False

    def rollback(self):
        self.rolled_back = True


def test_overview_marks_query_failure_as_unknown_not_zero():
    response = Response()
    db = FakeDB()
    payload = _ledger_unavailable(response, db, "overview")

    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "no-store"
    assert db.rolled_back is True
    assert payload["access_scope"] == "platform_owner"
    assert payload["telemetry_status"] == "unavailable"
    assert payload["counts"] is None
    assert payload["total_runs_7d"] is None
    assert payload["mutations_enabled"] is False


def test_operations_marks_unknown_rows_not_empty_rows():
    response = Response()
    payload = _ledger_unavailable(response, FakeDB(), "operations")

    assert response.status_code == 503
    assert payload["items"] is None
    assert payload["total"] is None


def test_run_detail_marks_unknown_run_not_missing_run():
    response = Response()
    payload = _ledger_unavailable(response, FakeDB(), "run")

    assert response.status_code == 503
    assert payload["run"] is None
    assert payload["events"] is None


def test_unconfigured_platform_reader_marks_metrics_unknown_not_zero():
    response = Response()
    payload = _ledger_unavailable(
        response,
        None,
        "overview",
        "platform_reader_not_configured_or_unavailable",
    )

    assert response.status_code == 503
    assert payload["telemetry_status"] == "unavailable"
    assert payload["unavailable_reason"] == "platform_reader_not_configured_or_unavailable"
    assert payload["counts"] is None
    assert payload["total_runs_7d"] is None


def test_overview_returns_real_tenant_ticket_and_pipeline_counts():
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from database.base import Base
    from database.models.control_room import PlatformOperationRun
    from database.models.core import Agent, Company, User
    from database.models.tickets import Customer, Ticket
    from app.api.control_room import get_control_room_overview

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    tables = [
        Company.__table__, User.__table__, Agent.__table__, Customer.__table__,
        Ticket.__table__, PlatformOperationRun.__table__,
    ]
    Base.metadata.create_all(bind=engine, tables=tables)
    now = datetime.now(timezone.utc)
    ticket_now = now.replace(tzinfo=None)

    try:
        with Session(engine) as db:
            db.add_all([
                Company(
                    id="company-active", name="Active Co", industry="software",
                    subscription_tier="growth", subscription_status="active",
                ),
                Company(
                    id="company-trial", name="Trial Co", industry="software",
                    subscription_tier="growth", subscription_status="trialing",
                ),
                User(
                    id="user-active", company_id="company-active",
                    email="active@example.invalid", password_hash="test", is_active=True,
                ),
                User(
                    id="user-inactive", company_id="company-active",
                    email="inactive@example.invalid", password_hash="test", is_active=False,
                ),
                Ticket(
                    id="ticket-open", company_id="company-active", channel="email",
                    status="open", created_at=ticket_now,
                ),
                Ticket(
                    id="ticket-processing", company_id="company-active", channel="email",
                    status="processing", created_at=ticket_now - timedelta(days=2),
                ),
                Ticket(
                    id="ticket-reopened", company_id="company-active", channel="email",
                    status="reopened", created_at=ticket_now - timedelta(days=10),
                ),
                Ticket(
                    id="ticket-review", company_id="company-active", channel="email",
                    status="awaiting_human", created_at=ticket_now - timedelta(days=2),
                ),
                Ticket(
                    id="ticket-closed", company_id="company-active", channel="email",
                    status="closed", created_at=ticket_now - timedelta(days=1),
                ),
                PlatformOperationRun(
                    id="run-running", trace_id="trace-running", company_id="company-active",
                    ticket_id="ticket-open", channel="email", pipeline_version="v2",
                    status="running", started_at=now,
                ),
                PlatformOperationRun(
                    id="run-completed", trace_id="trace-completed", company_id="company-active",
                    ticket_id="ticket-processing", channel="email", pipeline_version="v2",
                    status="completed", started_at=now - timedelta(days=1),
                ),
                PlatformOperationRun(
                    id="run-old-failed", trace_id="trace-old-failed", company_id="company-active",
                    ticket_id="ticket-review", channel="email", pipeline_version="v2",
                    status="failed", started_at=now - timedelta(days=9),
                ),
            ])
            db.commit()

            response = Response()
            payload = get_control_room_overview(response, SimpleNamespace(), db)

        assert response.status_code == 200
        assert payload["company_counts"] == {"total": 2, "active": 1}
        assert payload["active_users"] == 1
        assert payload["ticket_counts"] == {
            "received_7d": 4,
            "open_backlog": 4,
            "processing": 1,
            "reopened": 1,
            "needs_review": 1,
        }
        assert payload["counts"]["running"] == 1
        assert payload["counts"]["completed"] == 1
        assert payload["counts"]["failed"] == 0
        assert payload["total_runs_7d"] == 2
        assert payload["data_source"] == "companies, users, tickets, platform_operation_runs"
    finally:
        engine.dispose()


def test_operations_filters_company_status_and_provider_in_memory():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from database.base import Base
    from database.models.control_room import PlatformOperationEvent, PlatformOperationRun
    from database.models.core import Company
    from app.api.control_room import list_control_room_operations

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        bind=engine,
        tables=[Company.__table__, PlatformOperationRun.__table__, PlatformOperationEvent.__table__],
    )
    try:
        with Session(engine) as db:
            db.add_all([
                Company(
                    id="11111111-1111-4111-8111-111111111111",
                    name="Acme Support", industry="software", subscription_tier="growth",
                ),
                Company(
                    id="22222222-2222-4222-8222-222222222222",
                    name="Other Company", industry="software", subscription_tier="growth",
                ),
            ])
            db.flush()
            db.add_all([
                PlatformOperationRun(
                    id="run-acme", trace_id="trace-acme",
                    company_id="11111111-1111-4111-8111-111111111111",
                    ticket_id="ticket-acme", channel="email", pipeline_version="v2",
                    status="failed", selected_agent_id="agent-123",
                    started_at=datetime(2027, 1, 2, tzinfo=timezone.utc),
                ),
                PlatformOperationRun(
                    id="run-other", trace_id="trace-other",
                    company_id="22222222-2222-4222-8222-222222222222",
                    ticket_id="ticket-other", channel="webchat", pipeline_version="v1",
                    status="completed", started_at=datetime(2027, 1, 1, tzinfo=timezone.utc),
                ),
            ])
            db.flush()
            db.add(PlatformOperationEvent(
                id="event-acme", run_id="run-acme", trace_id="trace-acme",
                company_id="11111111-1111-4111-8111-111111111111", ticket_id="ticket-acme",
                event_type="provider.completed", component_type="provider",
                component_name="llm", provider="groq", status="completed",
            ))
            db.commit()

            payload = list_control_room_operations(
                Response(), SimpleNamespace(), db,
                page=1, per_page=25, status="failed", company="Acme",
                ticket_id="ticket-acme", channel="email", agent_id="agent-123",
                pipeline_version="v2", provider="groq", from_ts=None, to_ts=None,
            )

        assert payload["telemetry_status"] == "available"
        assert payload["total"] == 1
        assert [item["run_id"] for item in payload["items"]] == ["run-acme"]
        assert payload["items"][0]["company_name"] == "Acme Support"
        assert payload["items"][0]["selected_agent_id"] == "agent-123"
        assert payload["data_source"] == "platform_operation_runs + platform_operation_events"
    finally:
        engine.dispose()


from app.core import control_room_db


class FakeCursor:
    def __init__(self, row):
        self.row = row
        self.statements = []
        self.closed = False

    def execute(self, statement, parameters=None):
        self.statements.append(statement)

    def fetchone(self):
        return self.row

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, row):
        self.fake_cursor = FakeCursor(row)
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _valid_reader_row():
    return (
        control_room_db.READER_ROLE,
        "shobh_control_room_login",
        "on", "on",
        False, False, True, False, False, False, False,
        False, False, False, False, False, False,
        True, True,
        *([True] * len(control_room_db._REQUIRED_PRIVILEGES)),
        True,
    )


def test_postgres_app_engine_is_never_used_as_global_reader(monkeypatch):
    monkeypatch.delenv(control_room_db.CONTROL_ROOM_DATABASE_URL_ENV, raising=False)
    monkeypatch.setattr(
        control_room_db,
        "application_engine",
        SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
    )
    assert control_room_db._get_reader_engine() is None


def test_sqlite_local_engine_is_allowed_without_separate_reader(monkeypatch):
    local_engine = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))
    monkeypatch.delenv(control_room_db.CONTROL_ROOM_DATABASE_URL_ENV, raising=False)
    monkeypatch.setattr(control_room_db, "application_engine", local_engine)
    assert control_room_db._get_reader_engine() is local_engine


def test_postgres_reader_connection_is_restricted_and_verified():
    connection = FakeConnection(_valid_reader_row())
    control_room_db._validate_reader_connection(connection)
    assert connection.commits == 1
    assert connection.rollbacks == 0
    assert connection.fake_cursor.closed is True
    statements = "\n".join(connection.fake_cursor.statements)
    assert f"SET ROLE {control_room_db.READER_ROLE}" in statements
    assert "SET TRANSACTION READ ONLY" in statements
    assert "SET default_transaction_read_only = on" in statements


def test_postgres_reader_rejects_non_dedicated_login():
    row = list(_valid_reader_row())
    row[1] = "postgres"
    connection = FakeConnection(tuple(row))
    with pytest.raises(RuntimeError, match="least-privilege verification"):
        control_room_db._validate_reader_connection(connection)
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_postgres_reader_rejects_login_that_can_bypass_rls():
    row = list(_valid_reader_row())
    row[11] = True
    connection = FakeConnection(tuple(row))
    with pytest.raises(RuntimeError, match="least-privilege verification"):
        control_room_db._validate_reader_connection(connection)
    assert connection.commits == 0
    assert connection.rollbacks == 1


def test_postgres_reader_rejects_missing_table_read_grant():
    row = list(_valid_reader_row())
    row[19] = False
    connection = FakeConnection(tuple(row))
    with pytest.raises(RuntimeError, match="least-privilege verification"):
        control_room_db._validate_reader_connection(connection)
    assert connection.rollbacks == 1


def test_control_room_session_marks_postgres_transactions_read_only():
    class FakeTransaction:
        nested = False

    class FakeConnection:
        dialect = SimpleNamespace(name="postgresql")

        def __init__(self):
            self.statements = []

        def exec_driver_sql(self, statement):
            self.statements.append(statement)
            return SimpleNamespace(fetchone=lambda: _valid_reader_row())

    connection = FakeConnection()
    control_room_db._set_control_room_transaction_read_only(None, FakeTransaction(), connection)
    assert connection.statements[0] == "SET TRANSACTION READ ONLY"
    assert "current_setting('transaction_read_only')" in connection.statements[1]


def test_control_room_session_does_not_issue_postgres_sql_for_sqlite():
    class FakeTransaction:
        nested = False

    class FakeConnection:
        dialect = SimpleNamespace(name="sqlite")

        def exec_driver_sql(self, statement):
            raise AssertionError("SQLite must not receive PostgreSQL SQL")

    control_room_db._set_control_room_transaction_read_only(None, FakeTransaction(), FakeConnection())


def test_control_room_session_rechecks_reader_role_each_transaction():
    class FakeTransaction:
        nested = False

    class FakeResult:
        def fetchone(self):
            row = list(_valid_reader_row())
            row[6] = False
            return tuple(row)

    class FakeConnection:
        dialect = SimpleNamespace(name="postgresql")

        def __init__(self):
            self.statements = []

        def exec_driver_sql(self, statement):
            self.statements.append(statement)
            return FakeResult()

    connection = FakeConnection()
    with pytest.raises(RuntimeError, match="per-transaction verification"):
        control_room_db._set_control_room_transaction_read_only(None, FakeTransaction(), connection)
    assert connection.statements[0] == "SET TRANSACTION READ ONLY"
    assert "pg_roles" in connection.statements[1]


def test_postgres_reader_rejects_unlisted_customer_data_grants():
    row = list(_valid_reader_row())
    row[-1] = False
    connection = FakeConnection(tuple(row))
    with pytest.raises(RuntimeError, match="least-privilege verification"):
        control_room_db._validate_reader_connection(connection)
    assert connection.rollbacks == 1



def test_agent_inventory_reports_only_recorded_execution_metrics():
    from datetime import timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from database.base import Base
    from database.models.control_room import PlatformOperationRun
    from database.models.core import Company, User
    from database.models.tickets import Customer, Ticket
    from database.models.variant_engine import AIAgentAssignment
    from app.api.control_room import list_control_room_agents

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        bind=engine,
        tables=[
            Company.__table__, User.__table__, Customer.__table__, Ticket.__table__,
            AIAgentAssignment.__table__, PlatformOperationRun.__table__,
        ],
    )
    now = datetime.now(timezone.utc)
    try:
        with Session(engine) as db:
            db.add(Company(
                id="company-agent", name="Agent Company", industry="software",
                subscription_tier="growth", subscription_status="active",
            ))
            db.flush()
            db.add(AIAgentAssignment(
                id="agent-123", company_id="company-agent", agent_name="Support Agent",
                agent_role="Support", domain="general", status="active",
                superglue_tool_status="active", approval_required=True,
            ))
            db.add_all([
                Ticket(
                    id="ticket-agent-1", company_id="company-agent", channel="email",
                    status="resolved", created_at=now.replace(tzinfo=None),
                ),
                Ticket(
                    id="ticket-agent-2", company_id="company-agent", channel="email",
                    status="open", created_at=now.replace(tzinfo=None),
                ),
                PlatformOperationRun(
                    id="run-agent-completed", trace_id="trace-agent-completed",
                    company_id="company-agent", ticket_id="ticket-agent-1",
                    selected_agent_id="agent-123", channel="email", pipeline_version="v2",
                    status="completed", duration_ms=120, started_at=now,
                ),
                PlatformOperationRun(
                    id="run-agent-failed", trace_id="trace-agent-failed",
                    company_id="company-agent", ticket_id="ticket-agent-2",
                    selected_agent_id="agent-123", channel="email", pipeline_version="v2",
                    status="failed", duration_ms=80, started_at=now - timedelta(days=1),
                ),
            ])
            db.commit()

            payload = list_control_room_agents(
                Response(), SimpleNamespace(), db,
                page=1, per_page=50, company=None, status=None,
            )

        assert payload["telemetry_status"] == "available"
        assert payload["summary"] == {"total": 1, "active": 1}
        assert payload["total"] == 1
        agent = payload["items"][0]
        assert agent["agent_id"] == "agent-123"
        assert agent["role"] == "Support"
        assert agent["tool_status"] == "active"
        assert agent["approval_required"] is True
        assert agent["executions_7d"] == {
            "total": 2,
            "completed": 1,
            "failed": 1,
            "running": 0,
            "sample_count": 2,
            "average_latency_ms": 100.0,
        }
        assert agent["runtime_health"] == "not_instrumented"
    finally:
        engine.dispose()

def test_insights_returns_only_safe_durable_aggregates():
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.api.control_room import get_control_room_insights
    from database.base import Base
    from database.models.ai_pipeline import ModelUsageLog
    from database.models.analytics import QAScore
    from database.models.billing import Transaction
    from database.models.core import Agent, Company, User
    from database.models.integration import AuditTrail, Integration
    from database.models.tickets import Customer, Ticket

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    tables = [
        Company.__table__, User.__table__, Agent.__table__, Customer.__table__,
        Ticket.__table__, ModelUsageLog.__table__, QAScore.__table__,
        Integration.__table__, AuditTrail.__table__, Transaction.__table__,
    ]
    Base.metadata.create_all(bind=engine, tables=tables)
    now = datetime.now(timezone.utc)
    try:
        with Session(engine) as db:
            db.add(Company(
                id="company-insights", name="Insights Co", industry="software",
                subscription_tier="growth", subscription_status="active",
            ))
            db.flush()
            db.add_all([
                Agent(
                    id="agent-insights", company_id="company-insights", name="Support",
                    variant="standard", status="active", capacity_used=2,
                    capacity_max=10, tickets_resolved=7,
                ),
                ModelUsageLog(
                    id="usage-insights", company_id="company-insights",
                    provider_name="groq", model_name="llama-test",
                    input_tokens=120, output_tokens=80, latency_ms=250,
                    status="success", created_at=now,
                    error_message="NEVER RETURN THIS ERROR TEXT",
                ),
                QAScore(
                    id="qa-insights", company_id="company-insights",
                    accuracy=90, tone=95, completeness=85, overall=90,
                    created_at=now,
                ),
                Integration(
                    id="integration-insights", company_id="company-insights",
                    integration_type="crm", name="CRM", status="connected",
                    credentials_encrypted="NEVER SELECT CREDENTIALS",
                    settings="NEVER SELECT SETTINGS",
                    error_message="NEVER SELECT ERROR TEXT",
                    last_sync=now, updated_at=now,
                ),
                AuditTrail(
                    id="audit-insights", company_id="company-insights",
                    actor_id="actor-1", actor_type="system", action="settings_change",
                    resource_type="integration", resource_id="integration-insights",
                    old_value="NEVER RETURN OLD VALUE", new_value="NEVER RETURN NEW VALUE",
                    ip_address="192.0.2.10", user_agent="NEVER RETURN USER AGENT",
                    created_at=now,
                ),
                Transaction(
                    id="transaction-insights", company_id="company-insights",
                    amount=12.50, currency="USD", status="completed",
                    transaction_type="charge", description="NEVER RETURN DESCRIPTION",
                    created_at=now,
                ),
            ])
            db.commit()
            response = Response()
            result = get_control_room_insights(
                response, days=7, user=SimpleNamespace(), db=db,
            )

        assert response.status_code == 200
        assert result["telemetry_status"] == "available"
        assert result["model_usage"]["sample_count"] == 1
        assert result["model_usage"]["items"][0]["input_tokens"] == 120
        assert result["model_usage"]["items"][0]["status"] == "success"
        assert result["quality"]["sample_count"] == 1
        assert result["quality"]["average_scores"]["overall"] == 90.0
        assert result["agents"]["health_status"] == "not_instrumented"
        assert result["agents"]["items"][0]["tickets_resolved_counter"] == 7
        assert result["integrations"]["items"][0]["stored_status"] == "connected"
        assert result["audit"]["sample_count"] == 1
        assert result["billing"]["items"][0]["recorded_amount"] == "12.50"
        assert result["ai_costs"]["status"] == "not_instrumented"
        assert result["provider_availability"]["status"] == "not_instrumented"
        rendered = str(result)
        for sensitive in (
            "NEVER RETURN THIS ERROR TEXT",
            "NEVER SELECT CREDENTIALS",
            "NEVER SELECT SETTINGS",
            "NEVER SELECT ERROR TEXT",
            "NEVER RETURN OLD VALUE",
            "NEVER RETURN NEW VALUE",
            "192.0.2.10",
            "NEVER RETURN USER AGENT",
            "NEVER RETURN DESCRIPTION",
        ):
            assert sensitive not in rendered
    finally:
        engine.dispose()



def test_quality_dashboard_separates_deterministic_and_model_judged_results():
    from datetime import timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from database.base import Base
    from database.models.core import Company
    from database.models.qa_score import QAReportCard
    from app.api.control_room import get_control_room_quality

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=[Company.__table__, QAReportCard.__table__])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with Session(engine) as db:
            db.add_all([
                Company(
                    id="company-quality-a", name="Quality A", industry="software",
                    subscription_tier="growth",
                ),
                Company(
                    id="company-quality-b", name="Quality B", industry="software",
                    subscription_tier="growth",
                ),
            ])
            db.flush()
            db.add_all([
                QAReportCard(
                    id="qa-pass", company_id="company-quality-a", conversation_id="conv-1",
                    channel="chat", overall_pass=True, score=90, flagged=False,
                    flag_reasons_json="[]", officer_status="none", created_at=now,
                ),
                QAReportCard(
                    id="qa-pending", company_id="company-quality-a", conversation_id="conv-2",
                    channel="email", overall_pass=False, score=65, flagged=True,
                    flag_reasons_json='["logic_check", "repeat_question"]',
                    officer_status="pending", created_at=now - timedelta(hours=1),
                    question_excerpt="PRIVATE CUSTOMER QUESTION",
                ),
                QAReportCard(
                    id="qa-reviewed", company_id="company-quality-b", conversation_id="conv-3",
                    channel="email", overall_pass=False, score=70, flagged=True,
                    flag_reasons_json='["angry_wording", "PRIVATE CUSTOMER TEXT"]',
                    officer_status="reviewed", officer_verdict="fail", officer_score=55,
                    officer_notes="PRIVATE REVIEW NOTE", created_at=now - timedelta(days=1),
                    question_excerpt="PRIVATE CUSTOMER QUESTION",
                ),
                QAReportCard(
                    id="qa-old", company_id="company-quality-b", conversation_id="conv-old",
                    channel="chat", overall_pass=True, score=100, flagged=False,
                    flag_reasons_json="[]", officer_status="none",
                    created_at=now - timedelta(days=60),
                ),
            ])
            db.commit()

            payload = get_control_room_quality(
                Response(), SimpleNamespace(), db,
                days=30, company=None, channel=None, page=1, per_page=25,
            )

        assert payload["telemetry_status"] == "available"
        assert payload["data_source"] == "qa_report_card + companies"
        summary = payload["summary"]
        assert summary["graded_total"] == 3
        assert summary["scored_samples"] == 3
        assert summary["average_deterministic_score"] == 75.0
        assert summary["deterministic_pass"] == 1
        assert summary["deterministic_fail"] == 2
        assert summary["deterministic_sample_count"] == 3
        assert summary["deterministic_pass_rate_pct"] == 33.3
        assert summary["flagged_count"] == 2
        assert summary["flagged_rate_pct"] == 66.7
        assert summary["officer_review"]["reviewed"] == 1
        assert summary["officer_review"]["pending"] == 1
        assert summary["officer_review"]["average_model_judged_score"] == 55.0
        assert summary["officer_review"]["verdicts"] == {
            "confirm": 0, "correct": 0, "fail": 1,
        }
        assert payload["by_channel"] == [
            {"channel": "email", "count": 2},
            {"channel": "chat", "count": 1},
        ]
        assert payload["top_flag_reasons"] == [
            {"reason": "angry_wording", "count": 1},
            {"reason": "logic_check", "count": 1},
            {"reason": "repeat_question", "count": 1},
        ]
        assert payload["total"] == 2
        assert {row["record_id"] for row in payload["items"]} == {"qa-pending", "qa-reviewed"}
        serialized = json.dumps(payload)
        assert "PRIVATE CUSTOMER" not in serialized
        assert "PRIVATE REVIEW NOTE" not in serialized
        assert "PRIVATE CUSTOMER TEXT" not in serialized
        assert "question_excerpt" not in serialized
        assert "officer_notes" not in serialized
        assert "evidence_json" not in serialized
        assert "checklist_json" not in serialized
    finally:
        engine.dispose()


def test_quality_dashboard_company_and_channel_filters_are_applied():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from database.base import Base
    from database.models.core import Company
    from database.models.qa_score import QAReportCard
    from app.api.control_room import get_control_room_quality

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=[Company.__table__, QAReportCard.__table__])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with Session(engine) as db:
            db.add(Company(
                id="company-filter", name="Filtered Company", industry="software",
                subscription_tier="growth",
            ))
            db.flush()
            db.add_all([
                QAReportCard(
                    id="qa-filter-email", company_id="company-filter", channel="email",
                    overall_pass=False, score=60, flagged=True,
                    flag_reasons_json='["logic_check"]', officer_status="pending",
                    created_at=now,
                ),
                QAReportCard(
                    id="qa-filter-chat", company_id="company-filter", channel="chat",
                    overall_pass=True, score=90, flagged=False,
                    flag_reasons_json="[]", officer_status="none", created_at=now,
                ),
            ])
            db.commit()

            payload = get_control_room_quality(
                Response(), SimpleNamespace(), db,
                days=30, company="Filtered Company", channel="email", page=1, per_page=25,
            )

        assert payload["summary"]["graded_total"] == 1
        assert payload["summary"]["average_deterministic_score"] == 60.0
        assert payload["total"] == 1
        assert [row["record_id"] for row in payload["items"]] == ["qa-filter-email"]
    finally:
        engine.dispose()


def test_quality_dashboard_marks_missing_platform_reader_as_unavailable():
    response = Response()
    payload = _ledger_unavailable(
        response,
        None,
        "quality",
        "platform_reader_not_configured_or_unavailable",
    )

    assert response.status_code == 503
    assert payload["telemetry_status"] == "unavailable"
    assert payload["items"] is None
    assert payload["summary"] is None
    assert payload["total"] is None


def test_quality_flag_reason_filter_never_returns_free_form_values():
    from app.api.control_room import _quality_flag_reasons

    reasons = _quality_flag_reasons(
        '["logic_check", "repeat_question", "CUSTOMER TEXT", "logic_check"]'
    )

    assert reasons == ["logic_check", "repeat_question"]



def test_agent_inventory_marks_missing_platform_reader_as_unavailable():
    response = Response()
    payload = _ledger_unavailable(
        response,
        None,
        "agents",
        "platform_reader_not_configured_or_unavailable",
    )

    assert response.status_code == 503
    assert payload["telemetry_status"] == "unavailable"
    assert payload["items"] is None
    assert payload["summary"] is None
    assert payload["total"] is None
    assert payload["data_source"] == "ai_agent_assignments + platform_operation_runs"



def test_models_dashboard_aggregates_catalogue_configuration_and_recorded_usage_safely():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.api.control_room import get_control_room_models
    from database.base import Base
    from database.models.ai_pipeline import APIProvider, ModelUsageLog, ServiceConfig
    from database.models.core import Agent, Company, User
    from database.models.tickets import Customer, Ticket

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=[
        Company.__table__, User.__table__, Agent.__table__, Customer.__table__,
        Ticket.__table__, APIProvider.__table__, ServiceConfig.__table__,
        ModelUsageLog.__table__,
    ])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with Session(engine) as db:
            db.add_all([
                Company(
                    id="company-model-a", name="Model A", industry="software",
                    subscription_tier="growth",
                ),
                Company(
                    id="company-model-b", name="Model B", industry="software",
                    subscription_tier="growth",
                ),
            ])
            db.add_all([
                APIProvider(
                    id="provider-groq", name="Groq", provider_type="llm",
                    is_active=True,
                ),
                APIProvider(
                    id="provider-mistral", name="Mistral", provider_type="llm",
                    is_active=False,
                ),
            ])
            db.flush()
            db.add_all([
                ServiceConfig(
                    id="config-groq-a", provider_id="provider-groq",
                    company_id="company-model-a", is_active=True,
                    api_key_encrypted="DO_NOT_RETURN_GROQ_SECRET",
                    api_secret_encrypted="DO_NOT_RETURN_GROQ_API_SECRET",
                ),
                ServiceConfig(
                    id="config-groq-b", provider_id="provider-groq",
                    company_id="company-model-b", is_active=False,
                    api_key_encrypted="DO_NOT_RETURN_SECOND_SECRET",
                ),
                ServiceConfig(
                    id="config-unlinked", provider_id=None,
                    company_id="company-model-b", is_active=True,
                    api_key_encrypted="DO_NOT_RETURN_UNLINKED_SECRET",
                ),
            ])
            db.add_all([
                ModelUsageLog(
                    id="usage-groq-success", company_id="company-model-a",
                    provider_name="groq", model_name="llama-test",
                    input_tokens=100, output_tokens=50, latency_ms=200,
                    status="success", created_at=now,
                    error_message="DO_NOT_RETURN_ERROR_MESSAGE",
                ),
                ModelUsageLog(
                    id="usage-groq-timeout", company_id="company-model-a",
                    provider_name="groq", model_name="llama-test",
                    input_tokens=120, output_tokens=0, latency_ms=400,
                    status="timeout", created_at=now,
                    error_message="DO_NOT_RETURN_SECOND_ERROR",
                ),
                ModelUsageLog(
                    id="usage-mistral-success", company_id="company-model-b",
                    provider_name="mistral", model_name="mistral-test",
                    input_tokens=80, output_tokens=40, latency_ms=None,
                    status="success", created_at=now,
                ),
            ])
            db.commit()

            payload = get_control_room_models(
                Response(), SimpleNamespace(), db, days=30,
            )

        assert payload["telemetry_status"] == "available"
        assert payload["data_source"] == "api_providers + service_configs + model_usage_logs"
        summary = payload["summary"]
        assert summary == {
            "provider_catalogue_count": 2,
            "catalogue_active_count": 1,
            "stored_configuration_count": 3,
            "active_stored_configuration_count": 2,
            "unlinked_configuration_count": 1,
            "unlinked_active_configuration_count": 1,
            "unmatched_configuration_count": 0,
            "unmatched_active_configuration_count": 0,
            "configured_tenant_count": 2,
            "recorded_call_count": 3,
            "model_count_with_recorded_usage": 2,
        }
        groq = next(item for item in payload["providers"] if item["name"] == "Groq")
        assert groq["catalogue_active"] is True
        assert groq["stored_configurations"] == {
            "total": 2, "active": 1, "inactive": 1, "tenant_count": 2,
        }
        assert groq["runtime_health"] == "not_instrumented"

        llama = next(item for item in payload["model_usage"] if item["model_name"] == "llama-test")
        assert llama["recorded_calls"] == 2
        assert llama["status_counts"] == [
            {"status": "success", "count": 1},
            {"status": "timeout", "count": 1},
        ]
        assert llama["stored_input_tokens"] == 220
        assert llama["stored_output_tokens"] == 50
        assert llama["average_latency_ms"] == 300.0
        assert llama["latency_sample_count"] == 2
        assert llama["token_source_status"] == "not_recorded_by_schema"
        assert payload["coverage"]["completeness"] == "unverified"
        assert payload["runtime_health"]["status"] == "not_instrumented"

        rendered = json.dumps(payload)
        for sensitive in (
            "DO_NOT_RETURN_GROQ_SECRET",
            "DO_NOT_RETURN_GROQ_API_SECRET",
            "DO_NOT_RETURN_SECOND_SECRET",
            "DO_NOT_RETURN_UNLINKED_SECRET",
            "DO_NOT_RETURN_ERROR_MESSAGE",
            "DO_NOT_RETURN_SECOND_ERROR",
        ):
            assert sensitive not in rendered
        assert "credentials_encrypted" not in rendered
        assert "api_key_encrypted" not in rendered
        assert "api_secret_encrypted" not in rendered
    finally:
        engine.dispose()


def test_models_dashboard_marks_missing_reader_as_unavailable():
    response = Response()
    payload = _ledger_unavailable(
        response,
        None,
        "models",
        "platform_reader_not_configured_or_unavailable",
    )

    assert response.status_code == 503
    assert payload["telemetry_status"] == "unavailable"
    assert payload["data_source"] == "api_providers + service_configs + model_usage_logs"
    assert payload["summary"] is None
    assert payload["providers"] is None
    assert payload["model_usage"] is None




def test_integration_inventory_uses_stored_metadata_and_ticket_channel_activity_only():
    from datetime import timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.api.control_room import get_control_room_integrations
    from database.base import Base
    from database.models.core import Agent, Company, User
    from database.models.integration import Integration
    from database.models.tickets import Channel, Customer, Ticket

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=[
        Company.__table__, User.__table__, Agent.__table__, Customer.__table__,
        Ticket.__table__, Channel.__table__, Integration.__table__,
    ])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with Session(engine) as db:
            db.add_all([
                Company(
                    id="company-integration-a", name="Integration A",
                    industry="software", subscription_tier="growth",
                ),
                Company(
                    id="company-integration-b", name="Integration B",
                    industry="software", subscription_tier="growth",
                ),
            ])
            db.add_all([
                Channel(
                    id="channel-email", name="Email", channel_type="email",
                    is_active=True,
                ),
                Channel(
                    id="channel-chat", name="Web chat", channel_type="chat",
                    is_active=True,
                ),
            ])
            db.flush()
            db.add_all([
                Integration(
                    id="integration-hubspot", company_id="company-integration-a",
                    integration_type="hubspot", name="HubSpot CRM", status="active",
                    credentials_encrypted="DO_NOT_RETURN_INTEGRATION_SECRET",
                    settings='{"health_check":{"message":"DO_NOT_READ_SETTINGS_MESSAGE"}}',
                    error_message="DO_NOT_RETURN_INTEGRATION_ERROR",
                    last_sync=now - timedelta(hours=2), updated_at=now,
                ),
                Integration(
                    id="integration-slack", company_id="company-integration-b",
                    integration_type="slack", name="Slack", status="revocation_failed",
                    credentials_encrypted="DO_NOT_RETURN_SECOND_SECRET",
                    settings='{"token":"DO_NOT_READ_SETTINGS_TOKEN"}',
                    error_message="DO_NOT_RETURN_SECOND_ERROR",
                    last_sync=None, updated_at=now - timedelta(days=1),
                ),
            ])
            db.add_all([
                Ticket(
                    id="ticket-email-1", company_id="company-integration-a",
                    channel="email", status="open", created_at=now,
                ),
                Ticket(
                    id="ticket-email-2", company_id="company-integration-a",
                    channel="email", status="resolved", created_at=now - timedelta(hours=1),
                ),
                Ticket(
                    id="ticket-chat-1", company_id="company-integration-b",
                    channel="chat", status="open", created_at=now - timedelta(hours=2),
                ),
            ])
            db.commit()

            payload = get_control_room_integrations(
                Response(), SimpleNamespace(), db, days=30,
            )

        assert payload["telemetry_status"] == "available"
        assert payload["data_source"] == "integrations + channels + tickets"
        assert payload["summary"] == {
            "integration_count": 2,
            "integration_type_status_groups": 2,
            "tenants_with_integrations": 2,
            "channel_catalogue_count": 2,
            "active_channel_catalogue_count": 2,
            "tickets_seen_in_window": 3,
            "channels_with_ticket_activity": 2,
        }
        hubspot = next(
            item for item in payload["integration_groups"]
            if item["integration_type"] == "hubspot"
        )
        assert hubspot["stored_status"] == "active"
        assert hubspot["integration_count"] == 1
        assert hubspot["tenant_count"] == 1
        assert hubspot["last_sync_recorded_at"] is not None
        assert {item["channel"] for item in payload["ticket_activity_by_channel"]} == {"email", "chat"}
        assert payload["health_check_note"].startswith("The latest integration test outcome")

        rendered = json.dumps(payload)
        for sensitive in (
            "DO_NOT_RETURN_INTEGRATION_SECRET",
            "DO_NOT_RETURN_INTEGRATION_ERROR",
            "DO_NOT_RETURN_SECOND_SECRET",
            "DO_NOT_RETURN_SECOND_ERROR",
            "DO_NOT_READ_SETTINGS_MESSAGE",
            "DO_NOT_READ_SETTINGS_TOKEN",
        ):
            assert sensitive not in rendered
        assert "credentials_encrypted" not in rendered
        assert '"settings":' not in rendered
        assert "error_message" not in rendered
    finally:
        engine.dispose()


def test_integration_inventory_marks_missing_platform_reader_as_unavailable():
    response = Response()
    payload = _ledger_unavailable(
        response,
        None,
        "integrations",
        "platform_reader_not_configured_or_unavailable",
    )

    assert response.status_code == 503
    assert payload["telemetry_status"] == "unavailable"
    assert payload["data_source"] == "integrations + channels + tickets"
    assert payload["summary"] is None
    assert payload["integration_groups"] is None
    assert payload["channels"] is None
    assert payload["ticket_activity_by_channel"] is None




def test_company_directory_aggregates_safe_tenant_operational_fields():
    from datetime import timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.api.control_room import list_control_room_companies
    from database.base import Base
    from database.models.core import Agent, Company, User
    from database.models.integration import Integration
    from database.models.tickets import Customer, Ticket

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=[
        Company.__table__, User.__table__, Agent.__table__, Customer.__table__,
        Ticket.__table__, Integration.__table__,
    ])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with Session(engine) as db:
            db.add_all([
                Company(
                    id="company-account-a", name="Account Alpha", industry="ecommerce",
                    subscription_tier="growth", subscription_status="active",
                    mode="production", is_trial=False,
                    created_at=now - timedelta(days=30),
                    paddle_customer_id="DO_NOT_RETURN_PADDLE_CUSTOMER",
                ),
                Company(
                    id="company-account-b", name="Account Beta", industry="saas",
                    subscription_tier="starter", subscription_status="suspended",
                    mode="shadow", is_trial=True, trial_tickets_used=4,
                    trial_started_at=now - timedelta(days=2),
                    trial_ends_at=now + timedelta(days=3),
                    created_at=now - timedelta(days=1),
                ),
            ])
            db.flush()
            db.add_all([
                User(
                    id="user-account-a1", company_id="company-account-a",
                    email="DO_NOT_RETURN_EMAIL_A", password_hash="DO_NOT_RETURN_HASH_A",
                    full_name="DO_NOT_RETURN_NAME_A", role="owner", is_active=True,
                ),
                User(
                    id="user-account-a2", company_id="company-account-a",
                    email="DO_NOT_RETURN_EMAIL_A2", password_hash="DO_NOT_RETURN_HASH_A2",
                    full_name="DO_NOT_RETURN_NAME_A2", role="member", is_active=False,
                ),
                User(
                    id="user-account-b1", company_id="company-account-b",
                    email="DO_NOT_RETURN_EMAIL_B", password_hash="DO_NOT_RETURN_HASH_B",
                    full_name="DO_NOT_RETURN_NAME_B", role="owner", is_active=True,
                ),
            ])
            db.add_all([
                Agent(
                    id="agent-account-a", company_id="company-account-a",
                    name="DO_NOT_RETURN_AGENT_NAME", variant="support",
                    status="active", tickets_resolved=17,
                ),
                Agent(
                    id="agent-account-b", company_id="company-account-b",
                    name="DO_NOT_RETURN_AGENT_NAME_B", variant="sales",
                    status="inactive", tickets_resolved=3,
                ),
            ])
            db.add_all([
                Ticket(
                    id="ticket-account-a-open", company_id="company-account-a",
                    channel="email", status="open", priority="critical",
                    sla_breached=True, created_at=now,
                    subject="DO_NOT_RETURN_TICKET_SUBJECT",
                    metadata_json='{"private":"DO_NOT_RETURN_TICKET_METADATA"}',
                ),
                Ticket(
                    id="ticket-account-a-old", company_id="company-account-a",
                    channel="email", status="resolved", priority="low",
                    sla_breached=False, created_at=now - timedelta(days=60),
                ),
                Ticket(
                    id="ticket-account-b-open", company_id="company-account-b",
                    channel="chat", status="crm_pending", priority="medium",
                    sla_breached=False, created_at=now - timedelta(hours=1),
                ),
            ])
            db.add_all([
                Integration(
                    id="integration-account-a1", company_id="company-account-a",
                    integration_type="hubspot", name="HubSpot",
                    status="active", credentials_encrypted="DO_NOT_RETURN_INTEGRATION_KEY",
                ),
                Integration(
                    id="integration-account-a2", company_id="company-account-a",
                    integration_type="slack", name="Slack",
                    status="error", credentials_encrypted="DO_NOT_RETURN_INTEGRATION_KEY_2",
                ),
            ])
            db.commit()

            payload = list_control_room_companies(
                Response(), SimpleNamespace(), db,
                page=1, per_page=25, search=None, subscription_status=None,
            )

        assert payload["telemetry_status"] == "available"
        assert payload["data_source"] == "companies + users + tickets + agents + integrations"
        assert payload["summary"] == {
            "total_companies": 2,
            "active_subscription_records": 1,
            "trial_companies": 1,
        }
        assert payload["total"] == 2
        alpha = next(item for item in payload["items"] if item["company_id"] == "company-account-a")
        beta = next(item for item in payload["items"] if item["company_id"] == "company-account-b")

        assert alpha["subscription_status"] == "active"
        assert alpha["subscription_tier"] == "growth"
        assert alpha["users"] == {"total": 2, "active": 1}
        assert alpha["tickets"] == {
            "created_30d": 1,
            "open_backlog": 1,
            "open_sla_breached": 1,
            "high_priority_backlog": 1,
            "window_days": 30,
        }
        assert alpha["agents"] == {
            "configured": 1,
            "stored_active_status": 1,
            "tickets_resolved_counter": 17,
        }
        assert alpha["integrations"] == {"stored_configuration_count": 2}
        assert beta["is_trial"] is True
        assert beta["trial_tickets_used"] == 4
        assert beta["subscription_status"] == "suspended"
        assert beta["tickets"]["open_backlog"] == 1

        serialized = json.dumps(payload)
        for private_value in (
            "DO_NOT_RETURN_PADDLE_CUSTOMER",
            "DO_NOT_RETURN_EMAIL_A",
            "DO_NOT_RETURN_HASH_A",
            "DO_NOT_RETURN_NAME_A",
            "DO_NOT_RETURN_AGENT_NAME",
            "DO_NOT_RETURN_TICKET_SUBJECT",
            "DO_NOT_RETURN_TICKET_METADATA",
            "DO_NOT_RETURN_INTEGRATION_KEY",
        ):
            assert private_value not in serialized
        assert "password_hash" not in serialized
        assert '"email":' not in serialized
        assert '"subject":' not in serialized
        assert "credentials_encrypted" not in serialized
    finally:
        engine.dispose()


def test_company_directory_search_and_subscription_filter_are_applied():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.api.control_room import list_control_room_companies
    from database.base import Base
    from database.models.core import Agent, Company, User
    from database.models.integration import Integration
    from database.models.tickets import Customer, Ticket

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=[
        Company.__table__, User.__table__, Agent.__table__, Customer.__table__,
        Ticket.__table__, Integration.__table__,
    ])
    try:
        with Session(engine) as db:
            db.add_all([
                Company(
                    id="company-search-a", name="Search Alpha", industry="saas",
                    subscription_tier="growth", subscription_status="active",
                ),
                Company(
                    id="company-search-b", name="Search Beta", industry="saas",
                    subscription_tier="starter", subscription_status="suspended",
                ),
            ])
            db.commit()
            payload = list_control_room_companies(
                Response(), SimpleNamespace(), db,
                page=1, per_page=25, search="Search Beta",
                subscription_status="suspended",
            )

        assert payload["total"] == 1
        assert payload["summary"] == {
            "total_companies": 1,
            "active_subscription_records": 0,
            "trial_companies": 0,
        }
        assert payload["items"][0]["company_id"] == "company-search-b"
    finally:
        engine.dispose()


def test_company_directory_marks_missing_reader_as_unavailable():
    response = Response()
    payload = _ledger_unavailable(
        response,
        None,
        "companies",
        "platform_reader_not_configured_or_unavailable",
    )

    assert response.status_code == 503
    assert payload["telemetry_status"] == "unavailable"
    assert payload["data_source"] == "companies + users + tickets + agents + integrations"
    assert payload["summary"] is None
    assert payload["items"] is None
    assert payload["total"] is None




def test_infrastructure_metrics_aggregate_safe_queue_and_pipeline_fields_only(monkeypatch):
    import asyncio
    from datetime import timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    import app.api.control_room as control_room_api
    from database.base import Base
    from database.models.control_room import PlatformOperationRun
    from database.models.core import Company, User
    from database.models.jarvis import JarvisMessageQueue
    from database.models.tickets import Customer, Ticket

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine, tables=[
        Company.__table__, User.__table__, Customer.__table__, Ticket.__table__,
        JarvisMessageQueue.__table__, PlatformOperationRun.__table__,
    ])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with Session(engine) as db:
            db.add(Company(
                id="company-infra", name="Infrastructure Test",
                industry="software", subscription_tier="growth",
            ))
            db.flush()
            db.add(Ticket(
                id="ticket-infra", company_id="company-infra",
                channel="email", status="open", created_at=now,
            ))
            db.add_all([
                JarvisMessageQueue(
                    id="queue-pending", company_id="company-infra",
                    user_id="PRIVATE_USER_ID_PENDING", session_id="PRIVATE_SESSION_PENDING",
                    message_content="PRIVATE QUEUE MESSAGE PENDING",
                    status="pending", queued_at=now - timedelta(minutes=5),
                    retry_count=2, error_message="PRIVATE QUEUE ERROR",
                ),
                JarvisMessageQueue(
                    id="queue-processing", company_id="company-infra",
                    user_id="PRIVATE_USER_ID_PROCESSING", session_id="PRIVATE_SESSION_PROCESSING",
                    message_content="PRIVATE QUEUE MESSAGE PROCESSING",
                    status="processing", queued_at=now - timedelta(minutes=3),
                    processing_started_at=now - timedelta(minutes=2),
                    retry_count=1,
                ),
                JarvisMessageQueue(
                    id="queue-completed", company_id="company-infra",
                    user_id="PRIVATE_USER_ID_COMPLETED", session_id="PRIVATE_SESSION_COMPLETED",
                    message_content="PRIVATE QUEUE MESSAGE COMPLETED",
                    response_content="PRIVATE QUEUE RESPONSE",
                    status="completed", queued_at=now - timedelta(minutes=10),
                    completed_at=now - timedelta(minutes=9), retry_count=0,
                ),
                JarvisMessageQueue(
                    id="queue-failed", company_id="company-infra",
                    user_id="PRIVATE_USER_ID_FAILED", session_id="PRIVATE_SESSION_FAILED",
                    message_content="PRIVATE QUEUE MESSAGE FAILED",
                    error_message="PRIVATE QUEUE FAILURE TEXT",
                    status="failed", queued_at=now - timedelta(minutes=8),
                    retry_count=3,
                ),
            ])
            db.add_all([
                PlatformOperationRun(
                    id="infra-run-running", trace_id="infra-trace-running",
                    company_id="company-infra", ticket_id="ticket-infra",
                    channel="email", pipeline_version="v2",
                    status="running", started_at=now - timedelta(minutes=4),
                ),
                PlatformOperationRun(
                    id="infra-run-completed", trace_id="infra-trace-completed",
                    company_id="company-infra", ticket_id="ticket-infra",
                    channel="email", pipeline_version="v2",
                    status="completed", started_at=now - timedelta(days=1),
                ),
                PlatformOperationRun(
                    id="infra-run-failed", trace_id="infra-trace-failed",
                    company_id="company-infra", ticket_id="ticket-infra",
                    channel="email", pipeline_version="v2",
                    status="failed", started_at=now - timedelta(days=9),
                ),
            ])
            db.commit()

            async def redis_healthy():
                return {"status": "healthy", "latency_ms": 1.25}

            async def celery_healthy():
                return {
                    "broker_status": "healthy",
                    "broker_latency_ms": 2.5,
                    "worker_status": "healthy",
                    "worker_count": 3,
                }

            monkeypatch.setattr(control_room_api, "_probe_control_room_redis", redis_healthy)
            monkeypatch.setattr(control_room_api, "_probe_control_room_celery", celery_healthy)

            response = Response()
            payload = asyncio.run(
                control_room_api.get_control_room_infrastructure(
                    response, SimpleNamespace(), db,
                )
            )

        assert response.status_code == 200
        assert payload["telemetry_status"] == "available"
        probes = payload["service_probes"]
        assert probes["database_reader"]["status"] == "healthy"
        assert probes["redis"] == {"status": "healthy", "latency_ms": 1.25}
        assert probes["celery"]["worker_count"] == 3

        queue = payload["queue_metrics"]["data"]["jarvis_message_queue"]
        assert queue["total"] == 4
        assert queue["pending"] == 1
        assert queue["processing"] == 1
        assert queue["completed"] == 1
        assert queue["failed"] == 1
        assert queue["retry_count_total"] == 6
        assert queue["oldest_pending_age_seconds"] >= 300
        assert queue["oldest_processing_age_seconds"] >= 120

        pipeline = payload["queue_metrics"]["data"]["ticket_pipeline"]
        assert pipeline["run_count"] == 2
        assert pipeline["status_counts"] == {"completed": 1, "running": 1}
        assert pipeline["currently_running"] == 1
        assert pipeline["oldest_running_age_seconds"] >= 240

        rendered = json.dumps(payload)
        for private_value in (
            "PRIVATE_USER_ID_PENDING",
            "PRIVATE_SESSION_PENDING",
            "PRIVATE QUEUE MESSAGE",
            "PRIVATE QUEUE RESPONSE",
            "PRIVATE QUEUE ERROR",
            "PRIVATE QUEUE FAILURE TEXT",
        ):
            assert private_value not in rendered
        for forbidden_field in (
            '"message_content":',
            '"response_content":',
            '"error_message":',
            '"user_id":',
            '"session_id":',
            '"worker_id":',
        ):
            assert forbidden_field not in rendered
        assert payload["limitations"]["uptime_history"].startswith("not_instrumented")
        assert payload["limitations"]["dead_letter_queue"].startswith("not included")
    finally:
        engine.dispose()


def test_infrastructure_dashboard_marks_queue_metrics_unknown_without_reader(monkeypatch):
    import asyncio

    import app.api.control_room as control_room_api

    async def redis_unavailable():
        return {"status": "unavailable", "latency_ms": 4.2, "error_type": "ConnectionError"}

    async def celery_unavailable():
        return {
            "broker_status": "unavailable",
            "broker_latency_ms": None,
            "worker_status": "not_checked",
            "worker_count": None,
        }

    monkeypatch.setattr(control_room_api, "_probe_control_room_redis", redis_unavailable)
    monkeypatch.setattr(control_room_api, "_probe_control_room_celery", celery_unavailable)

    response = Response()
    payload = asyncio.run(
        control_room_api.get_control_room_infrastructure(
            response, SimpleNamespace(), None,
        )
    )

    assert payload["telemetry_status"] == "partial"
    assert payload["service_probes"]["database_reader"]["status"] == "unavailable"
    assert payload["service_probes"]["redis"]["status"] == "unavailable"
    assert payload["service_probes"]["celery"]["broker_status"] == "unavailable"
    assert payload["queue_metrics"]["status"] == "unavailable"
    assert payload["queue_metrics"]["data"] is None
    assert payload["mutations_enabled"] is False

def test_company_directory_uses_explicit_reader_column_allowlist():
    import inspect

    from app.api.control_room import list_control_room_companies

    source = inspect.getsource(list_control_room_companies)
    assert "db.query(Company)" not in source
    for forbidden in (
        "Company.paddle_customer_id",
        "Company.paddle_subscription_id",
        "Company.updated_at",
    ):
        assert forbidden not in source
    for required in (
        'Company.id.label("company_id")',
        'Company.name.label("name")',
        'Company.industry.label("industry")',
        'Company.subscription_tier.label("subscription_tier")',
        'Company.subscription_status.label("subscription_status")',
        'Company.mode.label("mode")',
        'Company.created_at.label("created_at")',
        'Company.is_trial.label("is_trial")',
        'Company.trial_started_at.label("trial_started_at")',
        'Company.trial_ends_at.label("trial_ends_at")',
        'Company.trial_tickets_used.label("trial_tickets_used")',
    ):
        assert required in source

def test_control_room_audit_returns_action_metadata_only():
    from datetime import timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.api.control_room import get_control_room_audit
    from database.base import Base
    from database.models.core import Company, User
    from database.models.integration import AuditTrail

    engine=create_engine("sqlite:///:memory:",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(bind=engine,tables=[Company.__table__,User.__table__,AuditTrail.__table__])
    now=datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with Session(engine) as db:
            db.add(Company(id="audit-company",name="Audit Tenant",industry="software",subscription_tier="growth"))
            db.flush()
            db.add_all([
                AuditTrail(id="audit-1",company_id="audit-company",actor_id="actor-1",actor_type="user",action="settings_change",resource_type="company",resource_id="resource-1",old_value="DO_NOT_RETURN_OLD_VALUE",new_value="DO_NOT_RETURN_NEW_VALUE",ip_address="DO_NOT_RETURN_IP",user_agent="DO_NOT_RETURN_USER_AGENT",created_at=now),
                AuditTrail(id="audit-2",company_id="audit-company",actor_id="actor-2",actor_type="system",action="ticket_update",resource_type="ticket",resource_id="resource-2",old_value="DO_NOT_RETURN_OLD_VALUE_2",created_at=now-timedelta(days=2)),
            ])
            db.commit()
            payload=get_control_room_audit(Response(),SimpleNamespace(),db,page=1,per_page=25,days=30,action=None,actor_type=None,resource_type=None)
        assert payload["telemetry_status"]=="available"
        assert payload["summary"]=={"events":2,"distinct_actors":2,"companies_with_events":1}
        assert payload["items"][0]["action"]=="settings_change"
        assert payload["items"][0]["actor_id"]=="actor-1"
        rendered=json.dumps(payload)
        for private in ("DO_NOT_RETURN_OLD_VALUE","DO_NOT_RETURN_NEW_VALUE","DO_NOT_RETURN_IP","DO_NOT_RETURN_USER_AGENT"):
            assert private not in rendered
        for forbidden in ('"old_value":','"new_value":','"ip_address":','"user_agent":'):
            assert forbidden not in rendered
        assert "platform-scope immutable audit ledger" in payload["coverage_note"]
    finally:
        engine.dispose()


def test_control_room_audit_missing_reader_returns_unknown_not_empty():
    response=Response()
    payload=_ledger_unavailable(response,None,"audit","platform_reader_not_configured_or_unavailable")
    assert response.status_code==503
    assert payload["summary"] is None
    assert payload["items"] is None
    assert payload["data_source"]=="audit_trail + companies"


def test_control_room_incidents_only_returns_redacted_failure_metadata():
    from datetime import timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.api.control_room import get_control_room_incidents
    from database.base import Base
    from database.models.control_room import PlatformOperationEvent,PlatformOperationRun
    from database.models.core import Company,User
    from database.models.tickets import Customer,Ticket

    engine=create_engine("sqlite:///:memory:",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(bind=engine,tables=[
        Company.__table__,User.__table__,Customer.__table__,Ticket.__table__,
        PlatformOperationRun.__table__,PlatformOperationEvent.__table__,
    ])
    now=datetime.now(timezone.utc)
    try:
        with Session(engine) as db:
            db.add(Company(id="incident-company",name="Incident Tenant",industry="software",subscription_tier="growth"))
            db.flush()
            db.add(Ticket(id="incident-ticket",company_id="incident-company",channel="email",status="open",created_at=now.replace(tzinfo=None)))
            db.flush()
            db.add_all([
                PlatformOperationRun(id="incident-failed",trace_id="incident-trace-1",company_id="incident-company",ticket_id="incident-ticket",channel="email",pipeline_version="v2",status="failed",started_at=now-timedelta(minutes=3)),
                PlatformOperationRun(id="incident-complete",trace_id="incident-trace-2",company_id="incident-company",ticket_id="incident-ticket",channel="email",pipeline_version="v2",status="completed",started_at=now-timedelta(minutes=2)),
            ])
            db.flush()
            db.add(PlatformOperationEvent(id="incident-event",run_id="incident-failed",trace_id="incident-trace-1",company_id="incident-company",ticket_id="incident-ticket",event_type="stage_failed",component_type="pipeline",component_name="delivery",stage_name="deliver",attempt_number=1,status="failed",error_code="DELIVERY_TIMEOUT",redacted_error_summary="External delivery confirmation timed out",safe_metadata_json='{"note":"DO_NOT_RETURN_RAW_EVENT_METADATA"}',created_at=now))
            db.commit()
            payload=get_control_room_incidents(Response(),SimpleNamespace(),db,page=1,per_page=25,status="all",company=None,error_code=None,days=30)
        assert payload["telemetry_status"]=="available"
        assert payload["summary"]["failed"]==1
        assert payload["summary"]["total_exceptions"]==1
        assert payload["total"]==1
        item=payload["items"][0]
        assert item["run_id"]=="incident-failed"
        assert item["latest_redacted_failure"]["error_code"]=="DELIVERY_TIMEOUT"
        assert "DO_NOT_RETURN_RAW_EVENT_METADATA" not in json.dumps(payload)
        assert payload["mutations_enabled"] is False
        assert "retry marker" in payload["recovery_note"]
    finally:
        engine.dispose()


def test_control_room_incidents_marks_missing_reader_as_unknown():
    response=Response()
    payload=_ledger_unavailable(response,None,"incidents","platform_reader_not_configured_or_unavailable")
    assert response.status_code==503
    assert payload["summary"] is None
    assert payload["items"] is None
    assert payload["data_source"]=="platform_operation_runs + platform_operation_events"


def test_control_room_usage_aggregates_daily_usage_model_samples_and_transaction_groups():
    from datetime import timedelta
    from decimal import Decimal

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    from app.api.control_room import get_control_room_usage
    from database.base import Base
    from database.models.ai_pipeline import ModelUsageLog
    from database.models.billing import Transaction
    from database.models.billing_extended import UsageRecord
    from database.models.core import Agent, Company, User
    from database.models.tickets import Customer, Ticket

    engine=create_engine("sqlite:///:memory:",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(bind=engine,tables=[
        Company.__table__,User.__table__,Agent.__table__,Customer.__table__,Ticket.__table__,
        UsageRecord.__table__,ModelUsageLog.__table__,Transaction.__table__,
    ])
    now=datetime.now(timezone.utc).replace(tzinfo=None)
    try:
        with Session(engine) as db:
            db.add_all([
                Company(id="usage-company-a",name="Usage Alpha",industry="software",subscription_tier="growth"),
                Company(id="usage-company-b",name="Usage Beta",industry="commerce",subscription_tier="starter"),
            ])
            db.flush()
            db.add_all([
                UsageRecord(id="usage-a-today",company_id="usage-company-a",record_date=now.date(),record_month=now.strftime("%Y-%m"),tickets_used=15,voice_minutes_used=Decimal("4.50")),
                UsageRecord(id="usage-a-yesterday",company_id="usage-company-a",record_date=now.date()-timedelta(days=1),record_month=now.strftime("%Y-%m"),tickets_used=10,voice_minutes_used=Decimal("2.00")),
                UsageRecord(id="usage-b-today",company_id="usage-company-b",record_date=now.date(),record_month=now.strftime("%Y-%m"),tickets_used=7,voice_minutes_used=Decimal("0.00")),
                UsageRecord(id="usage-b-old",company_id="usage-company-b",record_date=now.date()-timedelta(days=60),record_month="2026-11",tickets_used=100,voice_minutes_used=Decimal("8.00")),
            ])
            db.add_all([
                ModelUsageLog(id="model-usage-1",company_id="usage-company-a",provider_name="Groq",model_name="llama-test",input_tokens=100,output_tokens=25,latency_ms=250,status="success",created_at=now),
                ModelUsageLog(id="model-usage-2",company_id="usage-company-b",provider_name="Groq",model_name="llama-test",input_tokens=60,output_tokens=15,latency_ms=350,status="timeout",created_at=now-timedelta(days=1)),
            ])
            db.add_all([
                Transaction(id="usage-transaction-1",company_id="usage-company-a",amount=Decimal("12.00"),currency="USD",status="completed",transaction_type="subscription",created_at=now),
                Transaction(id="usage-transaction-2",company_id="usage-company-b",amount=Decimal("5.00"),currency="EUR",status="pending",transaction_type="overage",created_at=now),
            ])
            db.commit()
            payload=get_control_room_usage(Response(),SimpleNamespace(),db,page=1,per_page=25,days=30)
        assert payload["telemetry_status"]=="available"
        assert payload["summary"]["tickets_used"]==32
        assert Decimal(payload["summary"]["voice_minutes_used"]) == Decimal("6.5")
        assert payload["summary"]["recorded_model_calls"]==2
        assert payload["summary"]["stored_input_tokens"]==160
        assert payload["summary"]["stored_output_tokens"]==40
        assert payload["summary"]["transaction_records"]==2
        assert len(payload["companies"])==2
        assert payload["cost_coverage"]["status"]=="unknown"
        assert payload["transactions_by_currency_status_type"][0]["recorded_amount"] in ("5.00","5")
        assert "DO_NOT_RETURN" not in json.dumps(payload)
    finally:
        engine.dispose()


def test_control_room_usage_marks_missing_reader_as_unknown():
    response=Response()
    payload=_ledger_unavailable(response,None,"usage","platform_reader_not_configured_or_unavailable")
    assert response.status_code==503
    assert payload["summary"] is None
    assert payload["items"] is None
    assert payload["data_source"]=="usage_records + model_usage_logs + transactions"

def test_control_room_configuration_redacts_secrets_and_separates_runtime_sources(monkeypatch):
    from types import SimpleNamespace

    import app.config as config_module
    from app.core.parwa_pipeline import llm_client

    sentinel_values = {
        "SECRET_KEY": "SECRET_KEY_SENTINEL",
        "JWT_SECRET_KEY": "JWT_SECRET_SENTINEL",
        "DATA_ENCRYPTION_KEY": "DATA_ENCRYPTION_SENTINEL",
        "MCP_AUTH_TOKEN": "MCP_AUTH_SENTINEL",
        "SUPERGLUE_AUTH_TOKEN": "SUPERGLUE_AUTH_SENTINEL",
        "DATABASE_URL": "postgresql://user:DATABASE_SENTINEL@db.invalid/app",
        "REDIS_URL": "redis://:REDIS_SENTINEL@redis.invalid/0",
        "GROQ_API_KEY": "GROQ_KEY_SENTINEL",
        "MISTRAL_API_KEY": "MISTRAL_KEY_SENTINEL",
        "NVIDIA_API_KEY": "NVIDIA_KEY_SENTINEL",
        "GOOGLE_AI_API_KEY": "GOOGLE_KEY_SENTINEL",
        "CEREBRAS_API_KEY": "CEREBRAS_KEY_SENTINEL",
        "AI21_API_KEY": "AI21_KEY_SENTINEL",
    }
    settings = SimpleNamespace(
        ENVIRONMENT="production", APP_VERSION="test-build", DEBUG=False,
        LLM_PRIMARY_PROVIDER="google", LLM_FALLBACK_PROVIDER="groq",
        AI_LIGHT_MODEL="declared-light", AI_MEDIUM_MODEL="declared-medium",
        AI_HEAVY_MODEL="declared-heavy", AI_FAILOVER_MODEL="declared-failover",
        QA_ENABLED=True, QA_OFFICER_MODEL="", QA_OFFICER_ESCALATION_MODEL="",
        QA_OFFICER_DAILY_CAP=500, GHOSTWRITER_ENABLED=True, GHOSTWRITER_MODEL="",
        GHOSTWRITER_DAILY_CAP=50, STORAGE_BACKEND="local", RAZORPAY_TEST_MODE="true",
        **sentinel_values,
    )
    monkeypatch.setattr(config_module, "get_settings", lambda: settings)

    class FakePool:
        def get_status(self):
            return {"groq": {
                "available": True, "cooldown_seconds_left": 0,
                "total_calls": 12, "successes": 10, "failures": 2,
                "last_error": "POOL_ERROR_SENTINEL",
            }}

    monkeypatch.setattr(llm_client, "get_provider_pool", lambda: FakePool())

    from app.api.control_room import get_control_room_configuration
    payload = get_control_room_configuration(Response(), SimpleNamespace())
    rendered = json.dumps(payload)

    assert payload["telemetry_status"] == "available"
    assert payload["application"]["declared_settings"]["llm_primary_provider"] == "google"
    assert payload["application"]["secret_presence"]["jwt_signing_key"] is True
    assert payload["application"]["provider_credential_presence"]["groq"] is True
    assert payload["model_registry"]["candidate_count"] >= 1
    assert payload["provider_pool"]["scope"] == "this_backend_worker_process_only"
    assert payload["provider_pool"]["providers"][0]["recorded_calls"] == 12
    assert "last_error" not in rendered
    assert payload["configuration_change_control"]["status"] == "not_implemented"
    assert payload["mutations_enabled"] is False
    for secret in (*sentinel_values.values(), "POOL_ERROR_SENTINEL", "DATABASE_SENTINEL", "REDIS_SENTINEL"):
        assert secret not in rendered


def test_control_room_configuration_reports_partial_when_safe_sources_fail(monkeypatch):
    import app.config as config_module

    def raise_settings_error():
        raise RuntimeError("DO_NOT_RETURN_SETTINGS_ERROR")

    monkeypatch.setattr(config_module, "get_settings", raise_settings_error)
    from app.api.control_room import get_control_room_configuration
    payload = get_control_room_configuration(Response(), SimpleNamespace())

    assert payload["telemetry_status"] == "partial"
    assert payload["application"]["status"] == "unavailable"
    assert payload["application"]["declared_settings"] is None
    assert payload["configuration_change_control"]["status"] == "not_implemented"
    assert "DO_NOT_RETURN_SETTINGS_ERROR" not in json.dumps(payload)

def test_control_room_date_window_query_indexes_are_declared_in_model_metadata():
    from database.models.ai_pipeline import ModelUsageLog
    from database.models.billing import Transaction
    from database.models.billing_extended import UsageRecord
    from database.models.control_room import PlatformOperationEvent
    from database.models.integration import AuditTrail

    expected = (
        (UsageRecord, "ix_usage_records_record_date", ("record_date",)),
        (ModelUsageLog, "ix_model_usage_logs_created_at", ("created_at",)),
        (Transaction, "ix_transactions_created_at", ("created_at",)),
        (AuditTrail, "ix_audit_trail_created_at", ("created_at",)),
        (PlatformOperationEvent, "ix_platform_operation_events_error_code", ("error_code",)),
    )
    for model, index_name, columns in expected:
        indexes = {index.name: tuple(column.name for column in index.columns) for index in model.__table__.indexes}
        assert indexes.get(index_name) == columns

