"""Scope generic webhook idempotency to the owning tenant.

Revision ID: 057_webhook_tenant_idempotency
Revises: 056_harden_public_function_search_path
"""
from alembic import op
import sqlalchemy as sa

revision = "057_webhook_tenant_idempotency"
down_revision = "056_harden_public_function_search_path"
branch_labels = None
depends_on = None

OLD_INDEX = "ix_webhook_events_provider_event_id"
OLD_CONSTRAINT = "uq_webhook_provider_event_id"
NEW_INDEX = "ix_webhook_events_company_provider_event_id"


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("webhook_events"):
        return

    indexes = {item.get("name") for item in sa.inspect(bind).get_indexes("webhook_events")}
    if OLD_INDEX in indexes:
        op.drop_index(OLD_INDEX, table_name="webhook_events")

    constraints = {item.get("name") for item in sa.inspect(bind).get_unique_constraints("webhook_events")}
    if OLD_CONSTRAINT in constraints:
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table("webhook_events") as batch_op:
                batch_op.drop_constraint(OLD_CONSTRAINT, type_="unique")
        else:
            op.drop_constraint(OLD_CONSTRAINT, "webhook_events", type_="unique")

    if NEW_INDEX not in {item.get("name") for item in sa.inspect(bind).get_indexes("webhook_events")}:
        op.create_index(
            NEW_INDEX,
            "webhook_events",
            ["company_id", "provider", "event_id"],
            unique=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("webhook_events"):
        return

    indexes = {item.get("name") for item in sa.inspect(bind).get_indexes("webhook_events")}
    if NEW_INDEX in indexes:
        op.drop_index(NEW_INDEX, table_name="webhook_events")
    if OLD_INDEX not in indexes:
        op.create_index(
            OLD_INDEX,
            "webhook_events",
            ["provider", "event_id"],
            unique=True,
        )
