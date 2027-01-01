"""Create durable, tenant-isolated SHOBH platform operation ledger.

Revision ID: 059_platform_operation_ledger
Revises: 058_integration_requirements
"""
from alembic import op
import sqlalchemy as sa

revision = "059_platform_operation_ledger"
down_revision = "058_integration_requirements"
branch_labels = None
depends_on = None


def _create_tenant_policies(table_name: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    preparer = bind.dialect.identifier_preparer
    table = f"public.{preparer.quote(table_name)}"
    predicate = "(company_id)::text = app.current_tenant_id()"
    for action in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        policy = preparer.quote(f"parwa_company_id_tenant_{action.lower()}")
        bind.exec_driver_sql(f"DROP POLICY IF EXISTS {policy} ON {table}")
        if action == "SELECT":
            sql = f"CREATE POLICY {policy} ON {table} FOR SELECT TO PUBLIC USING ({predicate})"
        elif action == "INSERT":
            sql = f"CREATE POLICY {policy} ON {table} FOR INSERT TO PUBLIC WITH CHECK ({predicate})"
        elif action == "UPDATE":
            sql = f"CREATE POLICY {policy} ON {table} FOR UPDATE TO PUBLIC USING ({predicate}) WITH CHECK ({predicate})"
        else:
            sql = f"CREATE POLICY {policy} ON {table} FOR DELETE TO PUBLIC USING ({predicate})"
        bind.exec_driver_sql(sql)
    # Match existing policy strategy from migration 055; do not FORCE RLS.
    bind.exec_driver_sql(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    bind.exec_driver_sql(f"REVOKE ALL ON TABLE {table} FROM PUBLIC")
    roles = [
        row[0] for row in bind.exec_driver_sql(
            "SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')"
        ).fetchall()
    ]
    if roles:
        quoted_roles = ", ".join(preparer.quote(role) for role in roles)
        bind.exec_driver_sql(f"REVOKE ALL ON TABLE {table} FROM {quoted_roles}")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("platform_operation_runs"):
        op.create_table(
            "platform_operation_runs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("trace_id", sa.String(36), nullable=False),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("ticket_id", sa.String(36), sa.ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False),
            sa.Column("channel", sa.String(50), nullable=False, server_default="unknown"),
            sa.Column("variant_tier", sa.String(100)),
            sa.Column("pipeline_version", sa.String(50), nullable=False, server_default="v2"),
            sa.Column("selected_agent_id", sa.String(36)),
            sa.Column("status", sa.String(24), nullable=False, server_default="running"),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.Column("completed_at", sa.DateTime(timezone=True)),
            sa.Column("duration_ms", sa.Integer()),
            sa.Column("retry_of_run_id", sa.String(36), sa.ForeignKey("platform_operation_runs.id", ondelete="SET NULL")),
            sa.Column("final_ticket_status", sa.String(50)),
            sa.Column("delivery_status", sa.String(50)),
            sa.Column("crm_push_status", sa.String(50)),
            sa.Column("safe_summary_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
            sa.UniqueConstraint("trace_id", name="uq_platform_operation_runs_trace_id"),
        )
    if not inspector.has_table("platform_operation_events"):
        op.create_table(
            "platform_operation_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("run_id", sa.String(36), sa.ForeignKey("platform_operation_runs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("trace_id", sa.String(36), nullable=False),
            sa.Column("company_id", sa.String(36), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
            sa.Column("ticket_id", sa.String(36), sa.ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("component_type", sa.String(40), nullable=False, server_default="pipeline"),
            sa.Column("component_name", sa.String(120), nullable=False),
            sa.Column("stage_name", sa.String(120)),
            sa.Column("provider", sa.String(80)),
            sa.Column("model", sa.String(120)),
            sa.Column("tool", sa.String(120)),
            sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True)),
            sa.Column("completed_at", sa.DateTime(timezone=True)),
            sa.Column("duration_ms", sa.Integer()),
            sa.Column("error_code", sa.String(80)),
            sa.Column("redacted_error_summary", sa.String(300)),
            sa.Column("safe_metadata_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        )

    specs = (
        ("ix_platform_operation_runs_company_id", "platform_operation_runs", ["company_id"]),
        ("ix_platform_operation_runs_ticket_id", "platform_operation_runs", ["ticket_id"]),
        ("ix_platform_operation_runs_status", "platform_operation_runs", ["status"]),
        ("ix_platform_operation_runs_company_started", "platform_operation_runs", ["company_id", "started_at"]),
        ("ix_platform_operation_runs_status_started", "platform_operation_runs", ["status", "started_at"]),
        ("ix_platform_operation_runs_ticket_started", "platform_operation_runs", ["ticket_id", "started_at"]),
        ("ix_platform_operation_events_run_id", "platform_operation_events", ["run_id"]),
        ("ix_platform_operation_events_trace_id", "platform_operation_events", ["trace_id"]),
        ("ix_platform_operation_events_company_id", "platform_operation_events", ["company_id"]),
        ("ix_platform_operation_events_ticket_id", "platform_operation_events", ["ticket_id"]),
        ("ix_platform_operation_events_run_created", "platform_operation_events", ["run_id", "created_at"]),
        ("ix_platform_operation_events_company_created", "platform_operation_events", ["company_id", "created_at"]),
    )
    for name, table, columns in specs:
        existing = {idx["name"] for idx in sa.inspect(bind).get_indexes(table)}
        if name not in existing:
            op.create_index(name, table, columns, unique=False)

    _create_tenant_policies("platform_operation_runs")
    _create_tenant_policies("platform_operation_events")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        prep = bind.dialect.identifier_preparer
        for table in ("platform_operation_events", "platform_operation_runs"):
            qualified = f"public.{prep.quote(table)}"
            for action in ("select", "insert", "update", "delete"):
                policy = prep.quote(f"parwa_company_id_tenant_{action}")
                bind.exec_driver_sql(f"DROP POLICY IF EXISTS {policy} ON {qualified}")
    op.drop_table("platform_operation_events")
    op.drop_table("platform_operation_runs")
