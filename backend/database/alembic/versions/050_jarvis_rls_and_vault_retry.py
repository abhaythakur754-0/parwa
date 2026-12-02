"""Close public Jarvis table access and install the atomic vault retry RPC.

Revision ID: 050_jarvis_rls_and_vault_retry
Revises: 049_paddle_tenant_rls
"""
from alembic import op

revision = "050_jarvis_rls_and_vault_retry"
down_revision = "049_paddle_tenant_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    # This table was historically created from application startup instead
    # of Alembic. Create it here first so a fresh database is secured by the
    # same policy/ACL pass as every other Jarvis table.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.jarvis_message_queue (
            id VARCHAR(36) PRIMARY KEY,
            company_id VARCHAR(36),
            user_id VARCHAR(36) NOT NULL,
            session_id VARCHAR(36) NOT NULL,
            message_content TEXT NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            queue_position INTEGER,
            queued_at TIMESTAMP DEFAULT NOW(),
            processing_started_at TIMESTAMP,
            completed_at TIMESTAMP,
            response_content TEXT,
            response_metadata TEXT,
            knowledge_used TEXT,
            error_message TEXT,
            retry_count INTEGER DEFAULT 0,
            max_retries INTEGER DEFAULT 1,
            worker_id VARCHAR(50)
        )
        """
    )

    # The vault was created manually in older hosted environments and was
    # missing from the Alembic chain. Bootstrap its indexed/core columns here
    # so a clean install can reach the retry RPC migration.
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS public.parwa_escalation_vault (
            escalation_id VARCHAR(36) PRIMARY KEY,
            tenant_id VARCHAR(255) NOT NULL,
            original_ticket_id VARCHAR(255),
            notification_key VARCHAR(255),
            escalation_source VARCHAR(100),
            payload JSONB,
            human_status VARCHAR(50) DEFAULT 'pending',
            reprocess_status VARCHAR(50) DEFAULT 'pending',
            reprocess_attempts INTEGER DEFAULT 0,
            crm_status VARCHAR(50) DEFAULT 'pending',
            claimed_by_agent_id VARCHAR(36),
            claimed_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT NOW(),
            updated_at TIMESTAMP DEFAULT NOW()
        )
        """
    )

    for index_name, column_name in (
        ("ix_jarvis_queue_status", "status"),
        ("ix_jarvis_queue_session", "session_id"),
        ("ix_jarvis_queue_queued_at", "queued_at"),
    ):
        op.execute(
            f"CREATE INDEX IF NOT EXISTS {index_name} "
            f"ON public.jarvis_message_queue ({column_name})"
        )

    # Remove every anon policy from application-owned Jarvis/vault tables,
    # not only the policy name used by migration 042.
    op.execute(
        """
        DO $$
        DECLARE p RECORD;
        BEGIN
          FOR p IN
            SELECT schemaname, tablename, policyname
            FROM pg_policies
            WHERE schemaname = 'public'
              AND (left(tablename, 7) = 'jarvis_' OR tablename = 'parwa_escalation_vault')
              AND 'anon' = ANY(roles)
          LOOP
            EXECUTE format(
              'DROP POLICY IF EXISTS %I ON %I.%I',
              p.policyname, p.schemaname, p.tablename
            );
          END LOOP;

          -- ACLs are independently required before RLS is evaluated. Revoke
          -- both anon and authenticated so a future permissive policy cannot
          -- accidentally reopen these application-owned tables.
          FOR p IN
            SELECT tablename
            FROM pg_tables
            WHERE schemaname = 'public'
              AND (left(tablename, 7) = 'jarvis_' OR tablename = 'parwa_escalation_vault')
          LOOP
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', p.tablename);
            EXECUTE format('REVOKE ALL PRIVILEGES ON TABLE public.%I FROM anon, authenticated', p.tablename);
            EXECUTE format('GRANT ALL PRIVILEGES ON TABLE public.%I TO service_role', p.tablename);
            EXECUTE format('DROP POLICY IF EXISTS srv_full_access ON public.%I', p.tablename);
            EXECUTE format(
              'CREATE POLICY srv_full_access ON public.%I FOR ALL TO service_role USING (true) WITH CHECK (true)',
              p.tablename
            );
          END LOOP;
        END $$;
        """
    )

    # RPC must be atomic. A read-then-write fallback can lose increments under
    # concurrent guidance attempts and can bypass the max-retry safety limit.
    op.execute(
        """
        DO $$
        BEGIN
          IF to_regclass('public.parwa_escalation_vault') IS NULL THEN
            RAISE EXCEPTION 'public.parwa_escalation_vault is required for guidance retry tracking';
          END IF;
          IF NOT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'parwa_escalation_vault'
              AND column_name = 'reprocess_attempts'
          ) THEN
            RAISE EXCEPTION 'parwa_escalation_vault.reprocess_attempts is required for guidance retry tracking';
          END IF;
        END $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.increment_reprocess_attempts(p_escalation_id text)
        RETURNS integer
        LANGUAGE plpgsql
        SECURITY INVOKER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE new_count integer;
        BEGIN
          UPDATE public.parwa_escalation_vault
          SET reprocess_attempts = COALESCE(reprocess_attempts, 0) + 1,
              updated_at = timezone('utc', now())
          WHERE escalation_id = p_escalation_id
          RETURNING reprocess_attempts INTO new_count;

          IF NOT FOUND THEN
            RETURN -1;
          END IF;
          RETURN new_count;
        END;
        $$;
        """
    )
    op.execute(
        "REVOKE ALL ON FUNCTION public.increment_reprocess_attempts(text) "
        "FROM PUBLIC, anon, authenticated"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION public.increment_reprocess_attempts(text) "
        "TO service_role"
    )
    op.execute("NOTIFY pgrst, 'reload schema'")


def downgrade() -> None:
    # Intentionally do not restore the unsafe anon policies or ACLs, and keep
    # the atomic retry function available. A downgrade must not reopen access.
    pass
