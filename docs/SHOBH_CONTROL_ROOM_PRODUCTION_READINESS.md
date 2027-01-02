# SHOBH Control Room — Production Readiness Runbook

**Repository:** abhaythakur754-0/parwa  
**Branch:** main  
**Purpose:** Define the release gate for the owner-only Control Room. A successful build is necessary but not sufficient: production readiness also requires the isolated PostgreSQL reader, owner allowlisting, live service health and post-deploy verification.

## 1. Current delivery boundary

The Control Room currently provides read-only owner views for:

- Command Center, Live Operations and run timelines.
- Agent Monitoring, Platform Insights and Quality & Evaluations.
- Models & AI Providers, Integrations & Channels and Companies & Accounts.
- Infrastructure & Queues, Incidents & Recovery, Usage & Cost, Security & Audit, and Platform Configuration.

The Control Room does not enable production mutations. Retry/replay, tenant suspend/reactivate, connector changes, provider changes, configuration writes and billing actions remain disabled. The legacy DLQ retry endpoint is not graph re-execution and must not be presented as successful recovery.

## 2. Required production configuration

### 2.1 Apply database migrations

Apply the repository's Alembic migrations through the current head before provisioning the Control Room reader. The reader setup SQL specifically requires migration 060_qa_report_card first; the current Control Room query-performance migration 061_control_room_query_indexes must also be applied so the time-window and failure-code queries have their supporting indexes.

Verify the expected tables exist:

- companies, users, tickets, agents, integrations, channels.
- platform_operation_runs, platform_operation_events.
- qa_report_card, api_providers, service_configs, model_usage_logs.
- usage_records, transactions, audit_trail.

Do not run the reader setup SQL against an unmigrated schema.

### 2.2 Provision the isolated read-only platform reader

Run backend/scripts/setup_control_room_reader.sql as the database owner / PostgreSQL administrator, after migrations are current.

The script creates:

- shobh_control_room_reader: NOLOGIN, BYPASSRLS, non-superuser, no DDL privileges.
- shobh_control_room_login: LOGIN, NOBYPASSRLS, non-superuser, member only of the reader role.

Set the login password interactively in the trusted database administration surface (the SQL comments show \password shobh_control_room_login). Do not place the password in source, SQL files, issue comments, logs or chat.

The script revokes prior grants and then grants only the listed tables/columns. The application verifies role attributes, membership and exact column privileges for every PostgreSQL reader connection and marks telemetry unavailable when validation fails.

### 2.3 Configure backend environment

Set these keys in the backend service's secret/configuration manager:

| Key | Required | Meaning |
|---|---:|---|
| SHOBH_CONTROL_ROOM_DATABASE_URL | Yes for production PostgreSQL | Dedicated connection URL for shobh_control_room_login; never reuse the tenant application credential. |
| SHOBH_CONTROL_ROOM_OWNER_USER_IDS | Required in production | Comma-separated exact user IDs allowed to open the owner console. An empty or missing value denies every Control Room request in production. |
| ENVIRONMENT | Required | Set to `production` so the explicit owner allowlist is mandatory. |\n| DATABASE_URL | Existing backend requirement | Normal application database connection; must not be replaced by the reader URL. |

The owner check also requires the account to have is_platform_admin = true and role owner. In production (and any unrecognized environment), the owner allowlist must be non-empty and contain the exact account ID. A missing or empty allowlist fails closed; only local/development/test environments retain the optional allowlist behavior.

For Render-hosted services, prefer the database's internal connection URL when the app and database are in the same workspace and region. External database clients must use TLS as required by the database provider. Confirm the workspace, region, project-environment isolation and current service configuration before wiring credentials.

Do not copy secrets into render.yaml, source control, test fixtures, output logs or support messages. Never reveal secret values while auditing environment configuration.

## 3. Release verification

A Control Room release is not accepted just because the GitHub workflow or Vercel check is green.

### CI and source

1. Confirm the intended commit is the latest main head.
2. Require frontend lint, type check, production build, unit tests and browser smoke tests to pass.
3. Require backend lint, SQLite and PostgreSQL migration checks, database/RLS regressions, Control Room owner-access tests, security regressions, pipeline/integration tests and live API tests to pass.
4. Confirm the workflow's verified source snapshot step is successful.
5. Confirm Vercel reports the intended commit's deployment as successful/live. A queued or building deployment is not production success.

### Render and database

1. Confirm the correct Render workspace and production environment before inspecting resources.
2. Verify the backend and frontend services are healthy and the latest intended commit is deployed.
3. Verify the backend environment contains the required key names without printing their values.
4. Verify the Control Room database URL uses the dedicated login role, not the tenant application role.
5. Verify Alembic is at the current head and the expected tables exist.
6. Verify the reader role is not superuser, cannot login, has BYPASSRLS only on the reader role, and has no membership outside the intended login role.
7. Verify the reader login has no write grants, no broad table grants outside the allowlist, and cannot read secrets, PII or customer content.
8. Call the database-backed owner endpoints and require telemetry_status = available; a 503/unknown response is a configuration failure, not an empty dashboard.
9. Verify unauthenticated access is rejected, a non-platform owner is rejected, and an allowlisted platform owner succeeds.
10. Verify responses use Cache-Control: no-store.

### Application behavior

1. Run a synthetic ticket through the actual production-like pipeline path and confirm a durable operation run and stage timeline appear.
2. Verify customer delivery and CRM synchronization separately; one must not be inferred from the other.
3. Check that model usage and ticket metering records appear only when writers actually persisted them.
4. Check that provider and integration pages describe stored configuration separately from live connectivity.
5. Confirm no raw customer message, prompt, completion, credential, token, database URL or free-form integration error appears in owner responses.
6. Confirm recovery and configuration mutation controls remain disabled until their dedicated safety gates are implemented and tested.

## 4. Operational acceptance criteria

The following are hard release requirements for the live Control Room:

- Owner-only access enforced server-side on every API route.
- Dedicated, verified, read-only PostgreSQL reader active in production.
- No fallback from a failed PostgreSQL reader to a broad tenant application session.
- Correct, column-scoped privileges verified on connect and transaction.
- Unknown telemetry displayed as unavailable, never silently converted to zero.
- All dashboard reads are uncached/no-store.
- CI and deployment are green for the same commit.
- A synthetic end-to-end ticket produces an inspectable durable timeline.
- No production recovery or configuration action can execute without an idempotency/impact/audit/verification workflow.
- The Control Room's date-window and incident error-code filters have their supporting indexes from migration 061.

## 5. Known limitations — not to be mislabeled as production capabilities

| Area | Current truth | Work required for full capability |
|---|---|---|
| Provider health | Provider-pool counters are per process; durable global state is not available. | Append-only provider health/circuit events and worker identity/heartbeat. |
| Model usage and cost | ModelUsageLog rows are recorded samples with unverified coverage/token provenance. AI cost is unknown. | Instrument every LLM path; distinguish provider-reported usage; add an effective-dated rate card, cache units and currency. |
| Integrations | Stored status/last-sync is not a live external connection probe. | Normalized health-test event records and safe read-only connector probes. |
| Incidents | Incident list covers failed/degraded/escalated durable pipeline runs only. | Unified provider/queue/integration incident model and verified incident lifecycle. |
| Recovery | No safe graph replay action is exposed. | Idempotency proof, downstream side-effect reconciliation, bounded preview/confirmation, domain-service execution and post-action verification. |
| Audit | Current audit view reads tenant audit_trail metadata. It is not a global owner-action log. | Append-only platform-scope action/access ledger; record owner reads, exports, rejected access and every privileged action. |
| Platform configuration | Safe inventory only; no effective-version history or mutations. | Versioned scoped config, validate/preview/apply/verify/rollback, audit and regression gates. |
| Infrastructure | Health probes are point-in-time. They do not establish historical uptime or host CPU/RAM/disk. | Durable metrics/time series and verified hosting-provider metrics. |
| Customer account controls | Inventory only. | Audited suspend/reactivate and subscription flows with preview, approval, idempotency and verification. |

## 6. Go / no-go rule

**GO** only when all CI and deployment gates in section 3 pass for the same main commit, the production reader connection is verified, owner access is proven, and the synthetic end-to-end ticket is visible in the live console.

**NO-GO** when the reader URL/role is missing or unverified, required migration is absent, owner access is ambiguous, any CI/security/browser test fails, the deployment is not live, or a dashboard reports fabricated/unknown data as zero/healthy.

A read-only dashboard can be safe and useful before all future owner actions exist. It must not be described as a fully automated recovery/configuration control plane until the remaining items in section 5 are implemented and independently verified.
