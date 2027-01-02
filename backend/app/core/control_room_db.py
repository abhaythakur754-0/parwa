"""Read-only, platform-wide database access for the SHOBH Control Room.

PostgreSQL RLS cannot be bypassed by setting the Python tenant-bypass flag.
Production Control Room reads therefore require a dedicated login that may
SET ROLE to a narrowly granted BYPASSRLS reader role. That role gets only
column-level access to company/user/ticket summary fields and full SELECT
access to the redacted operation ledger tables.

SQLite local/CI databases have no PostgreSQL RLS and continue to use the
application engine. PostgreSQL never falls back to the tenant application
session: missing reader configuration is reported as unavailable, not zero.
"""
from __future__ import annotations

import logging
import os
import threading
from typing import Generator, Optional

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from database.base import _enforce_postgres_sslmode, engine as application_engine

logger = logging.getLogger("parwa.control_room.database")

CONTROL_ROOM_DATABASE_URL_ENV = "SHOBH_CONTROL_ROOM_DATABASE_URL"
READER_ROLE = "shobh_control_room_reader"
LOGIN_ROLE = "shobh_control_room_login"
_REQUIRED_PRIVILEGES = (
    "has_table_privilege(current_user, 'public.platform_operation_runs', 'SELECT')",
    "has_table_privilege(current_user, 'public.platform_operation_events', 'SELECT')",
    "has_column_privilege(current_user, 'public.jarvis_message_queue', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.jarvis_message_queue', 'status', 'SELECT')",
    "has_column_privilege(current_user, 'public.jarvis_message_queue', 'queued_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.jarvis_message_queue', 'processing_started_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.jarvis_message_queue', 'completed_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.jarvis_message_queue', 'retry_count', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'name', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'subscription_status', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'industry', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'subscription_tier', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'mode', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'is_trial', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'trial_started_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'trial_ends_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.companies', 'trial_tickets_used', 'SELECT')",
    "has_column_privilege(current_user, 'public.users', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.users', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.users', 'is_active', 'SELECT')",
    "has_column_privilege(current_user, 'public.tickets', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.tickets', 'status', 'SELECT')",
    "has_column_privilege(current_user, 'public.tickets', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.tickets', 'channel', 'SELECT')",
    "has_column_privilege(current_user, 'public.tickets', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.tickets', 'priority', 'SELECT')",
    "has_column_privilege(current_user, 'public.tickets', 'sla_breached', 'SELECT')",
    "has_column_privilege(current_user, 'public.ai_agent_assignments', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.ai_agent_assignments', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.ai_agent_assignments', 'agent_name', 'SELECT')",
    "has_column_privilege(current_user, 'public.ai_agent_assignments', 'agent_role', 'SELECT')",
    "has_column_privilege(current_user, 'public.ai_agent_assignments', 'domain', 'SELECT')",
    "has_column_privilege(current_user, 'public.ai_agent_assignments', 'status', 'SELECT')",
    "has_column_privilege(current_user, 'public.ai_agent_assignments', 'superglue_tool_status', 'SELECT')",
    "has_column_privilege(current_user, 'public.ai_agent_assignments', 'approval_required', 'SELECT')",
    "has_column_privilege(current_user, 'public.ai_agent_assignments', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.agents', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.agents', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.agents', 'variant', 'SELECT')",
    "has_column_privilege(current_user, 'public.agents', 'status', 'SELECT')",
    "has_column_privilege(current_user, 'public.agents', 'capacity_used', 'SELECT')",
    "has_column_privilege(current_user, 'public.agents', 'capacity_max', 'SELECT')",
    "has_column_privilege(current_user, 'public.agents', 'tickets_resolved', 'SELECT')",
    "has_column_privilege(current_user, 'public.model_usage_logs', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.model_usage_logs', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.model_usage_logs', 'provider_name', 'SELECT')",
    "has_column_privilege(current_user, 'public.model_usage_logs', 'model_name', 'SELECT')",
    "has_column_privilege(current_user, 'public.model_usage_logs', 'input_tokens', 'SELECT')",
    "has_column_privilege(current_user, 'public.model_usage_logs', 'output_tokens', 'SELECT')",
    "has_column_privilege(current_user, 'public.model_usage_logs', 'latency_ms', 'SELECT')",
    "has_column_privilege(current_user, 'public.model_usage_logs', 'status', 'SELECT')",
    "has_column_privilege(current_user, 'public.model_usage_logs', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.usage_records', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.usage_records', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.usage_records', 'record_date', 'SELECT')",
    "has_column_privilege(current_user, 'public.usage_records', 'tickets_used', 'SELECT')",
    "has_column_privilege(current_user, 'public.usage_records', 'voice_minutes_used', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_scores', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_scores', 'accuracy', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_scores', 'tone', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_scores', 'completeness', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_scores', 'overall', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_scores', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.integrations', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.integrations', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.integrations', 'integration_type', 'SELECT')",
    "has_column_privilege(current_user, 'public.integrations', 'name', 'SELECT')",
    "has_column_privilege(current_user, 'public.integrations', 'status', 'SELECT')",
    "has_column_privilege(current_user, 'public.integrations', 'last_sync', 'SELECT')",
    "has_column_privilege(current_user, 'public.integrations', 'updated_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.audit_trail', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.audit_trail', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.audit_trail', 'actor_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.audit_trail', 'actor_type', 'SELECT')",
    "has_column_privilege(current_user, 'public.audit_trail', 'action', 'SELECT')",
    "has_column_privilege(current_user, 'public.audit_trail', 'resource_type', 'SELECT')",
    "has_column_privilege(current_user, 'public.audit_trail', 'resource_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.audit_trail', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.transactions', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.transactions', 'amount', 'SELECT')",
    "has_column_privilege(current_user, 'public.transactions', 'currency', 'SELECT')",
    "has_column_privilege(current_user, 'public.transactions', 'status', 'SELECT')",
    "has_column_privilege(current_user, 'public.transactions', 'transaction_type', 'SELECT')",
    "has_column_privilege(current_user, 'public.transactions', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.channels', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.channels', 'name', 'SELECT')",
    "has_column_privilege(current_user, 'public.channels', 'channel_type', 'SELECT')",
    "has_column_privilege(current_user, 'public.channels', 'is_active', 'SELECT')",
    "has_column_privilege(current_user, 'public.channels', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'conversation_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'channel', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'overall_pass', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'score', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'flagged', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'flag_reasons_json', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'officer_status', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'officer_verdict', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'officer_score', 'SELECT')",
    "has_column_privilege(current_user, 'public.qa_report_card', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.api_providers', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.api_providers', 'name', 'SELECT')",
    "has_column_privilege(current_user, 'public.api_providers', 'provider_type', 'SELECT')",
    "has_column_privilege(current_user, 'public.api_providers', 'is_active', 'SELECT')",
    "has_column_privilege(current_user, 'public.api_providers', 'created_at', 'SELECT')",
    "has_column_privilege(current_user, 'public.service_configs', 'id', 'SELECT')",
    "has_column_privilege(current_user, 'public.service_configs', 'provider_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.service_configs', 'company_id', 'SELECT')",
    "has_column_privilege(current_user, 'public.service_configs', 'is_active', 'SELECT')",
    "has_column_privilege(current_user, 'public.service_configs', 'created_at', 'SELECT')",
)
_READER_VERIFICATION_SQL = f"""SELECT
    current_user,
    session_user,
    current_setting('default_transaction_read_only'),
    current_setting('transaction_read_only'),
    reader.rolcanlogin,
    reader.rolinherit,
    reader.rolbypassrls,
    reader.rolsuper,
    reader.rolcreatedb,
    reader.rolcreaterole,
    reader.rolreplication,
    login.rolbypassrls,
    login.rolsuper,
    login.rolinherit,
    login.rolcreatedb,
    login.rolcreaterole,
    login.rolreplication,
    (SELECT count(*) = 0 FROM pg_auth_members WHERE member = reader.oid),
    (SELECT count(*) = 0 FROM pg_auth_members WHERE member = login.oid AND roleid <> reader.oid),
    {', '.join(_REQUIRED_PRIVILEGES)},
    NOT EXISTS (
        SELECT 1
        FROM pg_class AS c
        JOIN pg_namespace AS n ON n.oid = c.relnamespace
        JOIN pg_attribute AS a ON a.attrelid = c.oid
        WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
          AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
          AND a.attnum > 0
          AND NOT a.attisdropped
          AND has_column_privilege(current_user, c.oid, a.attnum, 'SELECT')
          AND NOT (
              n.nspname = 'public' AND (
                  c.relname IN ('platform_operation_runs', 'platform_operation_events')
                  OR (c.relname = 'jarvis_message_queue' AND a.attname IN ('id', 'status', 'queued_at', 'processing_started_at', 'completed_at', 'retry_count'))
                  OR (c.relname = 'companies' AND a.attname IN ('id', 'name', 'subscription_status', 'industry', 'subscription_tier', 'mode', 'created_at', 'is_trial', 'trial_started_at', 'trial_ends_at', 'trial_tickets_used'))
                  OR (c.relname = 'users' AND a.attname IN ('id', 'company_id', 'is_active'))
                  OR (c.relname = 'tickets' AND a.attname IN ('id', 'company_id', 'status', 'created_at', 'channel', 'priority', 'sla_breached'))
                  OR (c.relname = 'ai_agent_assignments' AND a.attname IN ('id', 'company_id', 'agent_name', 'agent_role', 'domain', 'status', 'superglue_tool_status', 'approval_required', 'created_at'))
                  OR (c.relname = 'agents' AND a.attname IN ('id', 'company_id', 'variant', 'status', 'capacity_used', 'capacity_max', 'tickets_resolved'))
                  OR (c.relname = 'model_usage_logs' AND a.attname IN ('id', 'company_id', 'provider_name', 'model_name', 'input_tokens', 'output_tokens', 'latency_ms', 'status', 'created_at'))
                  OR (c.relname = 'usage_records' AND a.attname IN ('id', 'company_id', 'record_date', 'tickets_used', 'voice_minutes_used'))
                  OR (c.relname = 'qa_scores' AND a.attname IN ('id', 'accuracy', 'tone', 'completeness', 'overall', 'created_at'))
                  OR (c.relname = 'integrations' AND a.attname IN ('id', 'company_id', 'integration_type', 'name', 'status', 'last_sync', 'updated_at'))
                  OR (c.relname = 'channels' AND a.attname IN ('id', 'name', 'channel_type', 'is_active', 'created_at'))
                  OR (c.relname = 'audit_trail' AND a.attname IN ('id', 'company_id', 'actor_id', 'actor_type', 'action', 'resource_type', 'resource_id', 'created_at'))
                  OR (c.relname = 'transactions' AND a.attname IN ('id', 'amount', 'currency', 'status', 'transaction_type', 'created_at'))
                  OR (c.relname = 'qa_report_card' AND a.attname IN ('id', 'company_id', 'conversation_id', 'channel', 'overall_pass', 'score', 'flagged', 'flag_reasons_json', 'officer_status', 'officer_verdict', 'officer_score', 'created_at'))
                  OR (c.relname = 'api_providers' AND a.attname IN ('id', 'name', 'provider_type', 'is_active', 'created_at'))
                  OR (c.relname = 'service_configs' AND a.attname IN ('id', 'provider_id', 'company_id', 'is_active', 'created_at'))
              )
          )
    )
FROM pg_roles AS reader
JOIN pg_roles AS login ON login.rolname = session_user
WHERE reader.rolname = current_user"""


_engine_lock = threading.Lock()
_reader_engine: Optional[Engine] = None
_reader_engine_url: Optional[str] = None


class ControlRoomSession(Session):
    """Session type that makes every PostgreSQL transaction read-only."""


def _reader_row_is_valid(row) -> bool:
    """Validate the role, transaction mode, membership and exact read grants."""
    expected_privilege_count = len(_REQUIRED_PRIVILEGES)
    return bool(
        row
        and row[0] == READER_ROLE
        and row[1] == LOGIN_ROLE
        and row[2] == "on"
        and row[3] == "on"
        and row[4] is False
        and row[5] is False
        and row[6] is True
        and row[7] is False
        and row[8] is False
        and row[9] is False
        and row[10] is False
        and row[11] is False
        and row[12] is False
        and row[13] is False
        and row[14] is False
        and row[15] is False
        and row[16] is False
        and row[17] is True
        and row[18] is True
        and len(row[19:]) == expected_privilege_count + 1
        and all(value is True for value in row[19:19 + expected_privilege_count])
        and row[-1] is True
    )


@event.listens_for(ControlRoomSession, "after_begin")
def _set_control_room_transaction_read_only(session, transaction, connection) -> None:
    if connection.dialect.name == "postgresql" and not transaction.nested:
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        row = connection.exec_driver_sql(_READER_VERIFICATION_SQL).fetchone()
        if not _reader_row_is_valid(row):
            raise RuntimeError(
                "Control Room database role failed its per-transaction verification"
            )


def _validate_reader_connection(dbapi_connection) -> None:
    """Switch to and verify the least-privilege reader role on each connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute(f"SET ROLE {READER_ROLE}")
        cursor.execute("SET TRANSACTION READ ONLY")
        cursor.execute("SET default_transaction_read_only = on")
        cursor.execute(_READER_VERIFICATION_SQL)
        if not _reader_row_is_valid(cursor.fetchone()):
            raise RuntimeError(
                "Control Room database role failed its least-privilege verification"
            )
        dbapi_connection.commit()
    except Exception:
        dbapi_connection.rollback()
        raise
    finally:
        cursor.close()


def _get_reader_engine() -> Optional[Engine]:
    """Return the secured reader engine, or None when PostgreSQL is unconfigured."""
    global _reader_engine, _reader_engine_url

    configured_url = os.getenv(CONTROL_ROOM_DATABASE_URL_ENV, "").strip()
    if not configured_url:
        return application_engine if application_engine.dialect.name == "sqlite" else None

    secured_url = _enforce_postgres_sslmode(configured_url)
    with _engine_lock:
        if _reader_engine is not None and _reader_engine_url == secured_url:
            return _reader_engine

        from sqlalchemy.engine import make_url
        if make_url(secured_url).get_backend_name() != "postgresql":
            raise RuntimeError(
                f"{CONTROL_ROOM_DATABASE_URL_ENV} must use PostgreSQL"
            )

        reader_engine = create_engine(
            secured_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=2,
        )
        event.listen(reader_engine, "connect", _validate_reader_connection)

        previous_engine = _reader_engine
        _reader_engine = reader_engine
        _reader_engine_url = secured_url
        if previous_engine is not None:
            previous_engine.dispose()
        return _reader_engine


def get_control_room_db() -> Generator[Optional[Session], None, None]:
    """Yield a verified read-only platform-wide session, or None if unconfigured."""
    try:
        selected_engine = _get_reader_engine()
    except Exception as exc:
        logger.error(
            "control_room_reader_engine_unavailable error_type=%s",
            type(exc).__name__,
        )
        yield None
        return

    if selected_engine is None:
        yield None
        return

    db = ControlRoomSession(
        bind=selected_engine,
        autoflush=False,
        expire_on_commit=False,
    )
    try:
        yield db
    finally:
        db.rollback()
        db.close()
