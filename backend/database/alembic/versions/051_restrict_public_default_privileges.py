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
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # Existing hosted vault tables were missing fields written by the REST
    # adapter. Keep this idempotent for both new and already-running databases.
    bind.exec_driver_sql(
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
    bind.exec_driver_sql(
        """
        CREATE INDEX IF NOT EXISTS ix_parwa_escalation_vault_tenant_status
        ON public.parwa_escalation_vault (tenant_id, human_status, reprocess_status)
        """
    )

    # Use the actual migration owner. CI PostgreSQL and hosted Supabase can
    # use different role names; current_user always exists and owns objects
    # created by this migration connection.
    owner = bind.exec_driver_sql("SELECT current_user").scalar_one()
    api_roles = [
        row[0]
        for row in bind.exec_driver_sql(
            "SELECT rolname FROM pg_roles "
            "WHERE rolname IN ('anon', 'authenticated') ORDER BY rolname"
        ).fetchall()
    ]
    preparer = bind.dialect.identifier_preparer
    quoted_owner = preparer.quote(owner)
    quoted_grantees = ", ".join(preparer.quote(role) for role in api_roles)

    if quoted_grantees:
        for object_type in ("TABLES", "SEQUENCES", "FUNCTIONS"):
            bind.exec_driver_sql(
                f"ALTER DEFAULT PRIVILEGES FOR ROLE {quoted_owner} IN SCHEMA public "
                f"REVOKE ALL ON {object_type} FROM {quoted_grantees}"
            )

    # PostgreSQL grants EXECUTE to PUBLIC on newly created functions by default.
    bind.exec_driver_sql(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE {quoted_owner} "
        "REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC"
    )


def downgrade() -> None:
    # Deliberately do not restore broad default API grants on downgrade.
    pass
