"""Create the tenant-scoped QA report card used by quality analytics.

Revision ID: 060_qa_report_card
Revises: 059_platform_operation_ledger
"""
from alembic import op
import sqlalchemy as sa

revision = "060_qa_report_card"
down_revision = "059_platform_operation_ledger"
branch_labels = None
depends_on = None


def _create_tenant_policies() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    table = "public.qa_report_card"
    predicate = "(company_id)::text = app.current_tenant_id()"
    for action in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        policy = f"parwa_company_id_tenant_{action.lower()}"
        bind.exec_driver_sql(f'DROP POLICY IF EXISTS "{policy}" ON {table}')
        if action == "SELECT":
            sql = f'CREATE POLICY "{policy}" ON {table} FOR SELECT TO PUBLIC USING ({predicate})'
        elif action == "INSERT":
            sql = f'CREATE POLICY "{policy}" ON {table} FOR INSERT TO PUBLIC WITH CHECK ({predicate})'
        elif action == "UPDATE":
            sql = f'CREATE POLICY "{policy}" ON {table} FOR UPDATE TO PUBLIC USING ({predicate}) WITH CHECK ({predicate})'
        else:
            sql = f'CREATE POLICY "{policy}" ON {table} FOR DELETE TO PUBLIC USING ({predicate})'
        bind.exec_driver_sql(sql)

    # Match the tenant RLS policy used by the durable operation ledger.
    bind.exec_driver_sql(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    bind.exec_driver_sql(f"REVOKE ALL ON TABLE {table} FROM PUBLIC")
    roles = [
        row[0] for row in bind.exec_driver_sql(
            "SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated')"
        ).fetchall()
    ]
    if roles:
        quoted_roles = ", ".join(bind.dialect.identifier_preparer.quote(role) for role in roles)
        bind.exec_driver_sql(f"REVOKE ALL ON TABLE {table} FROM {quoted_roles}")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("qa_report_card"):
        op.create_table(
            "qa_report_card",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "company_id",
                sa.String(36),
                sa.ForeignKey("companies.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("conversation_id", sa.String(36)),
            sa.Column("channel", sa.String(20), nullable=True, server_default="chat"),
            sa.Column("overall_pass", sa.Boolean(), nullable=True, server_default=sa.true()),
            sa.Column("score", sa.Integer()),
            sa.Column("checklist_json", sa.Text(), nullable=True, server_default="{}"),
            sa.Column("evidence_json", sa.Text(), nullable=True, server_default="[]"),
            sa.Column("question_excerpt", sa.String(500)),
            sa.Column("flagged", sa.Boolean(), nullable=True, server_default=sa.false()),
            sa.Column("flag_reasons_json", sa.Text(), nullable=True, server_default="[]"),
            sa.Column("officer_status", sa.String(20), nullable=True, server_default="none"),
            sa.Column("officer_verdict", sa.String(20)),
            sa.Column("officer_score", sa.Integer()),
            sa.Column("officer_notes", sa.Text()),
            sa.Column("created_at", sa.DateTime(), nullable=True, server_default=sa.text("CURRENT_TIMESTAMP")),
        )

    required_columns = {
        "id", "company_id", "conversation_id", "channel", "overall_pass", "score",
        "checklist_json", "evidence_json", "question_excerpt", "flagged",
        "flag_reasons_json", "officer_status", "officer_verdict", "officer_score",
        "officer_notes", "created_at",
    }
    actual_columns = {column["name"] for column in sa.inspect(bind).get_columns("qa_report_card")}
    missing_columns = required_columns - actual_columns
    if missing_columns:
        raise RuntimeError(
            "qa_report_card exists but is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )

    indexes = (
        ("ix_qa_report_card_company_id", ["company_id"]),
        ("ix_qa_report_card_conversation_id", ["conversation_id"]),
        ("ix_qa_report_card_flagged", ["flagged"]),
        ("ix_qa_report_card_created_at", ["created_at"]),
        ("ix_qa_report_card_company_created", ["company_id", "created_at"]),
        ("ix_qa_report_card_company_flagged", ["company_id", "flagged"]),
    )
    for name, columns in indexes:
        current = {index["name"] for index in sa.inspect(bind).get_indexes("qa_report_card")}
        if name not in current:
            op.create_index(name, "qa_report_card", columns, unique=False)

    _create_tenant_policies()


def downgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("qa_report_card"):
        return
    row_count = bind.execute(sa.text("SELECT count(*) FROM qa_report_card")).scalar_one()
    if row_count:
        raise RuntimeError(
            "Refusing to drop qa_report_card because it contains QA history. "
            "Archive the records explicitly before downgrading."
        )
    op.drop_table("qa_report_card")
