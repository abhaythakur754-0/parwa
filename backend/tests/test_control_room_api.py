from datetime import datetime, timezone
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


