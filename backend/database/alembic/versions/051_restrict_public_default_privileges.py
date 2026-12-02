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

    # CI PostgreSQL and Supabase do not necessarily use the same owner
    # role. Harden the current migration owner and (when it exists and is
    # accessible) the conventional Supabase `postgres` owner. Only revoke
    # API-role defaults when those roles exist; keep service_role untouched.
    op.execute(
        """
        DO $
        DECLARE
            target_owner name;
            api_grantees text;
        BEGIN
            SELECT string_agg(format('%I', rolname), ', ')
              INTO api_grantees
            FROM pg_roles
            WHERE rolname IN ('anon', 'authenticated');

            FOR target_owner IN
                SELECT rolname::name
                FROM pg_roles
                WHERE (rolname = current_user OR rolname = 'postgres')
                  AND (
                    rolname = current_user
                    OR pg_has_role(current_user, oid, 'MEMBER')
                  )
            LOOP
                IF api_grantees IS NOT NULL THEN
                    EXECUTE format(
                        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON TABLES FROM %s',
                        target_owner, api_grantees
                    );
                    EXECUTE format(
                        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %s',
                        target_owner, api_grantees
                    );
                    EXECUTE format(
                        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM %s',
                        target_owner, api_grantees
                    );
                END IF;

                -- PUBLIC has a separate, global default EXECUTE grant.
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC',
                    target_owner
                );
            END LOOP;
        END
        $;
        """
    )


def downgrade() -> None:
    # Deliberately do not restore broad default API grants on downgrade.
    pass
