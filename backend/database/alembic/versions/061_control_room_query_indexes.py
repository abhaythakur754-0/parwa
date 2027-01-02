"""Add date/error-code indexes for platform-wide Control Room queries.

Revision ID: 061_control_room_query_indexes
Revises: 060_qa_report_card

These indexes support the read-only operational views' date-window and
error-code filters. PostgreSQL builds them CONCURRENTLY so large production
tables are not blocked by ordinary index creation.
"""
from alembic import op
import sqlalchemy as sa

revision = "061_control_room_query_indexes"
down_revision = "060_qa_report_card"
branch_labels = None
depends_on = None

_INDEXES = (
    ("ix_usage_records_record_date", "usage_records", ["record_date"]),
    ("ix_model_usage_logs_created_at", "model_usage_logs", ["created_at"]),
    ("ix_transactions_created_at", "transactions", ["created_at"]),
    ("ix_audit_trail_created_at", "audit_trail", ["created_at"]),
    ("ix_platform_operation_events_error_code", "platform_operation_events", ["error_code"]),
)


def _postgres_index_state(bind, table_name: str, index_name: str) -> bool | None:
    """Return valid/ready state, None if absent, including interrupted concurrent builds."""
    query = sa.text(
        """
        SELECT index_data.indisvalid AND index_data.indisready
        FROM pg_catalog.pg_index AS index_data
        JOIN pg_catalog.pg_class AS index_class
          ON index_class.oid = index_data.indexrelid
        JOIN pg_catalog.pg_class AS table_class
          ON table_class.oid = index_data.indrelid
        JOIN pg_catalog.pg_namespace AS table_schema
          ON table_schema.oid = table_class.relnamespace
        WHERE table_schema.nspname = current_schema()
          AND table_class.relname = :table_name
          AND index_class.relname = :index_name
        """
    )
    return bind.execute(
        query,
        {"table_name": table_name, "index_name": index_name},
    ).scalar_one_or_none()


def _sqlite_index_exists(bind, table_name: str, index_name: str) -> bool:
    return any(
        index.get("name") == index_name
        for index in sa.inspect(bind).get_indexes(table_name)
    )


def upgrade() -> None:
    bind = op.get_bind()
    context = op.get_context()

    if bind.dialect.name == "postgresql":
        # CREATE INDEX CONCURRENTLY cannot run inside a transaction block.
        # If an interrupted prior attempt left an invalid index, remove it
        # concurrently and rebuild it. Valid indexes are skipped on retry.
        with context.autocommit_block():
            for name, table_name, columns in _INDEXES:
                state = _postgres_index_state(bind, table_name, name)
                if state is True:
                    continue
                if state is False:
                    op.drop_index(
                        name,
                        table_name=table_name,
                        postgresql_concurrently=True,
                    )
                op.create_index(
                    name,
                    table_name,
                    columns,
                    unique=False,
                    postgresql_concurrently=True,
                )
        return

    for name, table_name, columns in _INDEXES:
        if not _sqlite_index_exists(bind, table_name, name):
            op.create_index(name, table_name, columns, unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    context = op.get_context()

    if bind.dialect.name == "postgresql":
        with context.autocommit_block():
            for name, table_name, _columns in reversed(_INDEXES):
                if _postgres_index_state(bind, table_name, name) is not None:
                    op.drop_index(
                        name,
                        table_name=table_name,
                        postgresql_concurrently=True,
                    )
        return

    for name, table_name, _columns in reversed(_INDEXES):
        if _sqlite_index_exists(bind, table_name, name):
            op.drop_index(name, table_name=table_name)
