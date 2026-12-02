"""Add the complete Supabase escalation-vault payload columns.

Revision ID: 052_escalation_vault_payload_columns
Revises: 051_restrict_public_default_privileges
"""
from alembic import op

revision = "052_escalation_vault_payload_columns"
down_revision = "051_restrict_public_default_privileges"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    # Migration 051 was already deployed before the full payload-column
    # alignment was added to its source. Keep this forward migration so
    # existing databases also acquire every column written by SupabaseVaultDB.
    op.execute(
        """
        ALTER TABLE public.parwa_escalation_vault
            ADD COLUMN IF NOT EXISTS original_query TEXT,
            ADD COLUMN IF NOT EXISTS ticket_type VARCHAR(255),
            ADD COLUMN IF NOT EXISTS complexity VARCHAR(100),
            ADD COLUMN IF NOT EXISTS required_action TEXT,
            ADD COLUMN IF NOT EXISTS action_details TEXT,
            ADD COLUMN IF NOT EXISTS knowledge_context TEXT,
            ADD COLUMN IF NOT EXISTS crm_data TEXT,
            ADD COLUMN IF NOT EXISTS customer_context TEXT,
            ADD COLUMN IF NOT EXISTS previous_attempts TEXT,
            ADD COLUMN IF NOT EXISTS failure_analysis TEXT,
            ADD COLUMN IF NOT EXISTS quality_score DOUBLE PRECISION,
            ADD COLUMN IF NOT EXISTS technique_log TEXT,
            ADD COLUMN IF NOT EXISTS variant_tier VARCHAR(100),
            ADD COLUMN IF NOT EXISTS wiki_section_c TEXT,
            ADD COLUMN IF NOT EXISTS wiki_patterns TEXT,
            ADD COLUMN IF NOT EXISTS escalation_context TEXT,
            ADD COLUMN IF NOT EXISTS combined_answer TEXT,
            ADD COLUMN IF NOT EXISTS formatted_response TEXT,
            ADD COLUMN IF NOT EXISTS human_guidance TEXT,
            ADD COLUMN IF NOT EXISTS guidance_timestamp TIMESTAMP,
            ADD COLUMN IF NOT EXISTS guidance_source VARCHAR(100),
            ADD COLUMN IF NOT EXISTS reprocess_result TEXT,
            ADD COLUMN IF NOT EXISTS reprocess_quality_score DOUBLE PRECISION,
            ADD COLUMN IF NOT EXISTS reprocess_technique_log TEXT,
            ADD COLUMN IF NOT EXISTS reprocess_started_at TIMESTAMP,
            ADD COLUMN IF NOT EXISTS reprocess_completed_at TIMESTAMP,
            ADD COLUMN IF NOT EXISTS crm_ticket_id VARCHAR(255),
            ADD COLUMN IF NOT EXISTS crm_provider VARCHAR(100),
            ADD COLUMN IF NOT EXISTS crm_updated_at TIMESTAMP,
            ADD COLUMN IF NOT EXISTS crm_response TEXT
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_parwa_escalation_vault_tenant_status
        ON public.parwa_escalation_vault
            (tenant_id, human_status, reprocess_status)
        """
    )


def downgrade() -> None:
    # Keep the vault payload schema intact when rolling application code back.
    pass
