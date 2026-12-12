"""Persist customer-facing integration requirements.

Revision ID: 058_integration_requirements
Revises: 050_webhook_tenant_idempotency
"""
from alembic import op
import sqlalchemy as sa
revision = "058_integration_requirements"
down_revision = "057_webhook_tenant_idempotency"
branch_labels = None
depends_on = None
def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("crm_analysis_results"):
        return
    columns = {column["name"] for column in sa.inspect(bind).get_columns("crm_analysis_results")}
    if "integration_requirements" not in columns:
        op.add_column("crm_analysis_results", sa.Column("integration_requirements", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
def downgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("crm_analysis_results"):
        return
    columns = {column["name"] for column in sa.inspect(bind).get_columns("crm_analysis_results")}
    if "integration_requirements" in columns:
        op.drop_column("crm_analysis_results", "integration_requirements")
