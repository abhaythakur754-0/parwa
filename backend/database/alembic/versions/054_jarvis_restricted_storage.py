"""Create isolated, tenant-scoped PostgreSQL storage for Jarvis and the vault.

Revision ID: 054_jarvis_restricted_storage
Revises: 053_revoke_public_app_function_execution
"""
import hashlib
import hmac
import os
from urllib.parse import unquote, urlsplit

from alembic import op
from sqlalchemy import text

revision = "054_jarvis_restricted_storage"
down_revision = "053_revoke_public_app_function_execution"
branch_labels = None
depends_on = None

LEGACY_STORES = (
    "jarvis_notifications",
    "jarvis_system_flags",
    "jarvis_audit_trail",
    "jarvis_quality_scores",
    "jarvis_quality_alerts",
    "jarvis_training_suggestions",
    "jarvis_agent_configs",
    "jarvis_client_skills",
    "jarvis_feature_flags",
    "jarvis_client_legal",
    "jarvis_provisioning_logs",
    "jarvis_training_data",
    "jarvis_batch_queue",
    "jarvis_inbox",
    "jarvis_sla_events",
    "jarvis_generated_reports",
    "jarvis_integration_pings",
    "jarvis_llm_costs",
    "jarvis_stuck_ticket_events",
    "jarvis_outbox_queue",
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    stores = ", ".join(f"'{name}'" for name in LEGACY_STORES)
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'jarvis_storage_app') THEN
            CREATE ROLE jarvis_storage_app NOLOGIN NOSUPERUSER NOCREATEDB
              NOCREATEROLE NOREPLICATION NOBYPASSRLS;
          END IF;
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'jarvis_storage_login') THEN
            CREATE ROLE jarvis_storage_login LOGIN NOINHERIT NOSUPERUSER NOCREATEDB
              NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 10;
          END IF;
        END $$;
        """
    )
    # Supabase's managed postgres role can create constrained roles, but it is
    # not a PostgreSQL superuser and cannot ALTER ROLE ... NOSUPERUSER. The
    # CREATE ROLE statements above set these flags at creation. For an
    # idempotent rerun, verify pre-existing roles rather than trying to mutate
    # role attributes that require superuser privileges.
    op.execute(
        """
        DO $
        DECLARE
          app_role RECORD;
          login_role RECORD;
        BEGIN
          SELECT rolsuper, rolcreaterole, rolcreatedb, rolreplication,
                 rolbypassrls, rolcanlogin
          INTO app_role
          FROM pg_roles WHERE rolname = 'jarvis_storage_app';
          IF NOT FOUND OR app_role.rolsuper OR app_role.rolcreaterole
             OR app_role.rolcreatedb OR app_role.rolreplication
             OR app_role.rolbypassrls OR app_role.rolcanlogin THEN
            RAISE EXCEPTION 'jarvis_storage_app must remain a non-login, non-privileged role';
          END IF;

          SELECT rolsuper, rolcreaterole, rolcreatedb, rolreplication,
                 rolbypassrls, rolcanlogin, rolinherit, rolconnlimit
          INTO login_role
          FROM pg_roles WHERE rolname = 'jarvis_storage_login';
          IF NOT FOUND OR login_role.rolsuper OR login_role.rolcreaterole
             OR login_role.rolcreatedb OR login_role.rolreplication
             OR login_role.rolbypassrls OR NOT login_role.rolcanlogin
             OR login_role.rolinherit OR login_role.rolconnlimit <> 10 THEN
            RAISE EXCEPTION 'jarvis_storage_login has unexpected or excessive role privileges';
          END IF;
        END $;
        """
    )
    # Keep a separate login credential without asking operators to copy the
    # Supabase pooler host or expose a database password in application code.
    # The same domain-separated HMAC is used by jarvis_storage.py at runtime.
    explicit_url = os.environ.get("JARVIS_DATABASE_URL", "")
    explicit_password = (
        unquote(urlsplit(explicit_url).password or "")
        if explicit_url else os.environ.get("JARVIS_DATABASE_PASSWORD", "")
    )
    master_password = bind.engine.url.password
    restricted_password = explicit_password
    if not restricted_password and master_password:
        restricted_password = hmac.new(
            str(master_password).encode("utf-8"),
            b"PARWA/JARVIS-DATABASE-LOGIN/V1",
            hashlib.sha256,
        ).hexdigest()
    if restricted_password:
        quoted_password = bind.execute(
            text("SELECT quote_literal(:password)"),
            {"password": restricted_password},
        ).scalar_one()
        op.execute(f"ALTER ROLE jarvis_storage_login PASSWORD {quoted_password}")
    elif os.environ.get("ENVIRONMENT", "development").lower() == "production":
        raise RuntimeError(
            "Stage 6 requires a DATABASE_URL password or explicit JARVIS_DATABASE_PASSWORD"
        )

    op.execute("GRANT jarvis_storage_app TO jarvis_storage_login WITH INHERIT FALSE, SET TRUE")
    op.execute("GRANT USAGE ON SCHEMA public TO jarvis_storage_app")
    op.execute("REVOKE CREATE ON SCHEMA public FROM jarvis_storage_app, jarvis_storage_login")
    op.execute(
        """
        DO $$
        BEGIN
          EXECUTE format(
            'GRANT CONNECT ON DATABASE %I TO jarvis_storage_login',
            current_database()
          );
        END $$;
        """
    )

    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS public.jarvis_legacy_records (
            id VARCHAR(36) PRIMARY KEY,
            tenant_id VARCHAR(255) NOT NULL,
            store_name VARCHAR(80) NOT NULL CHECK (store_name IN ({stores})),
            payload JSONB NOT NULL DEFAULT '{{}}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_jarvis_legacy_tenant_store_created "
        "ON public.jarvis_legacy_records (tenant_id, store_name, created_at DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_jarvis_legacy_tenant_store_id "
        "ON public.jarvis_legacy_records (tenant_id, store_name, id)"
    )

    for table in ("jarvis_legacy_records", "parwa_escalation_vault"):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        # Remove every pre-existing policy, including unexpected permissive
        # policies inherited from manual setup. Exactly one tenant-scoped
        # permissive policy remains for the restricted role.
        op.execute(
            f"""
            DO $$
            DECLARE policy RECORD;
            BEGIN
              FOR policy IN
                SELECT policyname FROM pg_policies
                WHERE schemaname = 'public' AND tablename = '{table}'
              LOOP
                EXECUTE format('DROP POLICY %I ON public.%I', policy.policyname, '{table}');
              END LOOP;
            END $$;
            """
        )
        op.execute(
            f"""
            CREATE POLICY jarvis_storage_tenant_access ON public.{table}
            FOR ALL TO jarvis_storage_app
            USING (tenant_id = NULLIF(current_setting('parwa.tenant_id', true), ''))
            WITH CHECK (tenant_id = NULLIF(current_setting('parwa.tenant_id', true), ''))
            """
        )
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table} "
            "TO jarvis_storage_app"
        )
        # Keep the broad Supabase API role away from the private vault tables;
        # its privileges on the other Jarvis collections are unchanged.
        op.execute(
            f"REVOKE ALL PRIVILEGES ON TABLE public.{table} "
            "FROM PUBLIC, anon, authenticated, service_role"
        )

    op.execute("REVOKE ALL ON FUNCTION public.increment_reprocess_attempts(text) FROM PUBLIC, anon, authenticated, service_role")
    op.execute("GRANT EXECUTE ON FUNCTION public.increment_reprocess_attempts(text) TO jarvis_storage_app")
    op.execute("NOTIFY pgrst, 'reload schema'")


def downgrade() -> None:
    # Retain private tables, roles, and restrictive RLS when application code
    # is rolled back; reverting these controls would reopen the old boundary.
    pass
