-- Run once as the database owner / postgres administrator in the SHOBH DB.
BEGIN;
-- Requires Alembic migration 060_qa_report_card to be applied first.
-- This provisions a dedicated platform-wide *read-only* role. It does not
-- alter the existing application DATABASE_URL or any production secret.
-- After running the SQL, set a strong password with:  \password shobh_control_room_login
-- Then configure SHOBH_CONTROL_ROOM_DATABASE_URL in the backend secret store.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'shobh_control_room_reader') THEN
        CREATE ROLE shobh_control_room_reader;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'shobh_control_room_login') THEN
        CREATE ROLE shobh_control_room_login;
    END IF;
END
$$;

ALTER ROLE shobh_control_room_reader
    NOLOGIN NOINHERIT BYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
ALTER ROLE shobh_control_room_login
    LOGIN NOINHERIT NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;

GRANT shobh_control_room_reader TO shobh_control_room_login;
DO $$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO shobh_control_room_login',
        current_database()
    );
END
$$;
GRANT USAGE ON SCHEMA public TO shobh_control_room_reader;
REVOKE CREATE ON SCHEMA public FROM shobh_control_room_reader;

-- These roles must not gain access to other privileged roles through old grants.
DO $$
DECLARE
    reader_oid OID;
    login_oid OID;
BEGIN
    SELECT oid INTO reader_oid FROM pg_roles WHERE rolname = 'shobh_control_room_reader';
    SELECT oid INTO login_oid FROM pg_roles WHERE rolname = 'shobh_control_room_login';
    IF EXISTS (SELECT 1 FROM pg_auth_members WHERE member = reader_oid) THEN
        RAISE EXCEPTION 'shobh_control_room_reader must not be a member of any other role';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_auth_members
        WHERE member = login_oid AND roleid <> reader_oid
    ) THEN
        RAISE EXCEPTION 'shobh_control_room_login must be a member only of the reader role';
    END IF;
END
$$;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM shobh_control_room_reader;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM shobh_control_room_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM shobh_control_room_login;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM shobh_control_room_login;

-- Keep tenant/company/user access column-scoped. The reader cannot SELECT
-- customer fields, email addresses, credentials, integration settings, or
-- ticket subjects/messages through these tables.
GRANT SELECT (id, name, subscription_status, industry, subscription_tier, mode, created_at, is_trial, trial_started_at, trial_ends_at, trial_tickets_used)
    ON TABLE public.companies TO shobh_control_room_reader;
GRANT SELECT (id, company_id, is_active)
    ON TABLE public.users TO shobh_control_room_reader;
GRANT SELECT (id, company_id, status, created_at, channel, priority, sla_breached)
    ON TABLE public.tickets TO shobh_control_room_reader;
GRANT SELECT (id, company_id, agent_name, agent_role, domain, status, superglue_tool_status, approval_required, created_at)
    ON TABLE public.ai_agent_assignments TO shobh_control_room_reader;

-- Legacy agent configuration counters; no live heartbeat or message data.
GRANT SELECT (id, company_id, variant, status, capacity_used, capacity_max, tickets_resolved)
    ON TABLE public.agents TO shobh_control_room_reader;

-- Durable model-usage counters only; no free-form error text or prompts.
GRANT SELECT (id, company_id, provider_name, model_name, input_tokens, output_tokens, latency_ms, status, created_at)
    ON TABLE public.model_usage_logs TO shobh_control_room_reader;

-- Daily tenant usage totals only; no user or customer content.
GRANT SELECT (id, company_id, record_date, tickets_used, voice_minutes_used)
    ON TABLE public.usage_records TO shobh_control_room_reader;

-- Global provider catalogue metadata only; no descriptions, endpoints or field schemas.
GRANT SELECT (id, name, provider_type, is_active, created_at)
    ON TABLE public.api_providers TO shobh_control_room_reader;

-- Tenant provider configuration counts only; no encrypted credentials,
-- endpoints, settings or customer-visible provider secrets.
GRANT SELECT (id, provider_id, company_id, is_active, created_at)
    ON TABLE public.service_configs TO shobh_control_room_reader;

-- Stored QA score fields only; no evaluation excerpts or free-form notes.
GRANT SELECT (id, accuracy, tone, completeness, overall, created_at)
    ON TABLE public.qa_scores TO shobh_control_room_reader;

-- Detailed quality records: intentionally exclude customer excerpts,
-- evidence/checklists and free-form officer notes.
GRANT SELECT (id, company_id, conversation_id, channel, overall_pass, score, flagged, flag_reasons_json, officer_status, officer_verdict, officer_score, created_at)
    ON TABLE public.qa_report_card TO shobh_control_room_reader;

-- Integration inventory state only; no encrypted credentials/settings/error details.
GRANT SELECT (id, company_id, integration_type, name, status, last_sync, updated_at)
    ON TABLE public.integrations TO shobh_control_room_reader;

-- Global channel catalogue only; no customer messages or channel credentials.
GRANT SELECT (id, name, channel_type, is_active, created_at)
    ON TABLE public.channels TO shobh_control_room_reader;

-- Audit identifiers/action metadata only; no old/new values or network metadata.
GRANT SELECT (id, company_id, actor_id, actor_type, action, resource_type, resource_id, created_at)
    ON TABLE public.audit_trail TO shobh_control_room_reader;

-- Transaction totals only; no descriptions, customer data or payment-provider IDs.
GRANT SELECT (id, amount, currency, status, transaction_type, created_at)
    ON TABLE public.transactions TO shobh_control_room_reader;

-- Durable Jarvis queue state only. Message/response bodies, identities,
-- worker task arguments and error messages remain inaccessible.
GRANT SELECT (id, status, queued_at, processing_started_at, completed_at, retry_count)
    ON TABLE public.jarvis_message_queue TO shobh_control_room_reader;

-- These ledger tables contain identifiers and redacted operational metadata,
-- not customer message bodies or credentials.
GRANT SELECT ON TABLE
    public.platform_operation_runs,
    public.platform_operation_events
TO shobh_control_room_reader;

-- Deliberately no write grants, sequence grants, table ownership, or grants
-- to the tenant-facing application login. The app verifies that no SELECT
-- privilege exists outside the explicit table/column allowlist and that every
-- PostgreSQL transaction is read-only before executing a dashboard query.
--
-- Do not reuse either role for any other application purpose.
COMMIT;
