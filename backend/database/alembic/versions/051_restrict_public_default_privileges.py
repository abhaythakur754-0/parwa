"""Restrict API-role defaults for future Postgres-owned public objects.

Revision ID: 051_restrict_public_default_privileges
Revises: 050_jarvis_rls_and_vault_retry
"""
from alembic import op

revision = "051_restrict_public_default_privileges"
down_revision = "050_jarvis_rls_and_vault_retry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return


    # Match the columns consumed by SupabaseVaultDB. Older hosted versions
    # had only the indexed metadata and a JSONB payload, while the adapter
    # writes the pipeline fields as individual text/scalar columns.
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
        "CREATE INDEX IF NOT EXISTS ix_parwa_escalation_vault_tenant_status "
        "ON public.parwa_escalation_vault (tenant_id, human_status, reprocess_status)"
    )

    # Keep service_role grants intact: server-side application helpers use the
    # service key. Remove automatic public/API-role access only.
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
        REVOKE ALL ON TABLES FROM anon, authenticated
        """
    )
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
        REVOKE ALL ON SEQUENCES FROM anon, authenticated
        """
    )
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
        REVOKE ALL ON FUNCTIONS FROM anon, authenticated
        """
    )

    # PostgreSQL grants EXECUTE to PUBLIC on newly created functions globally
    # by default. This revoke must be global (not IN SCHEMA); grant EXECUTE
    # explicitly to any API role that needs to call a new function.
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE postgres
        REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC
        """
    )


def downgrade() -> None:
    # Deliberately do not restore broad default API grants on downgrade.
    pass
