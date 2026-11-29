"""Scope generic webhook idempotency to the owning tenant.

Revision ID: 050_webhook_tenant_idempotency
Revises: 049_paddle_tenant_rls
"""
from alembic import op
import sqlalchemy as sa

revision = "050_webhook_tenant_idempotency"
down_revision = "049_paddle_tenant_rls"
branch_labels = None
depends_on = None

OLD_INDEX = "ix_webhook_events_provider_event_id"
NEW_INDEX = "ix_webhook_events_company_provider_event_id"


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("webhook_events"):
        return

    indexes = {item.get("name") for item in sa.inspect(bind).get_indexes("webhook_events")}
    if OLD_INDEX in indexes:
        op.drop_index(OLD_INDEX, table_name="webhook_events")
    if NEW_INDEX not in indexes:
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
