# PARWA Integration Platform — Day 1 Audit and Contracts

**Date:** 2026-11-29  
**Repository:** abhaythakur754-0/parwa  
**Branch:** two only  
**Baseline commit:** f85afaecd011aa37f0970cad4f04cd81a7b5a0ac  
**Scope:** Backend Integration Platform. Frontend, Agent reasoning/customer-care decisions, Jarvis and MFA are out of scope.

> This is the audit and design baseline for Days 2–5. The contracts below are the target design, not a claim that all capabilities are already implemented. Reuse and extend existing models/services; do not create duplicates without a demonstrated need.

## 1. Day 1 task completion

| Task | Work | Result |
|---|---|---|
| 1.1 | Audit integration models, services, APIs and database tables | Complete |
| 1.2 | Audit Superglue client, tenant accounts and connection lifecycle | Complete |
| 1.3 | Audit CRM Analyser client, recommendation response and onboarding flow | Complete |
| 1.4 | Audit schema discovery, custom connectors and OpenAPI import | Complete |
| 1.5 | Audit credential encryption, tenant isolation and permissions | Complete |
| 1.6 | Audit existing tests and CI workflows | Complete |
| 1.7 | Create implementation-versus-requirements matrix | Complete |
| 1.8 | Define canonical lifecycle and standard connector capability contract | Complete as a documented contract; implementation follows in Days 2–5 |

The repository instructions CLAUDE.md and AGENTS.md were read from branch two; their local Git blob hashes match the branch versions. The rules require minimal/surgical changes, reuse existing code, preserve tenant security, and understand affected execution paths by reading source modules and tracing callers, services, models, tests and side effects. Repository reviews use direct source inspection and LLM reasoning, not a generated dependency map.

**Review method for Days 2–5:** read the relevant source modules in full, trace callers and downstream consumers, inspect tests and distinguish mocks from live service calls, then make the smallest justified change. Re-run focused checks and use GitHub Actions for full backend/frontend/browser verification.

## 2. Existing architecture and source-file map

    CRM Analyser
      backend/app/core/crm_analyser_client.py
      backend/app/api/integrations.py
             |
             v
    Integration catalogue + tenant registry
      backend/app/core/integration_catalog.py
      backend/database/models/integration.py
      backend/app/services/integration_service.py
             |
             +-- Superglue lifecycle and tenant account
             |   backend/app/api/superglue_systems.py
             |   backend/app/core/superglue_client.py
             |   backend/app/core/superglue_tenant_accounts.py
             |   backend/app/core/superglue_tool_generator.py
             |
             +-- DB/custom/API discovery
             |   backend/app/core/schema_metadata.py
             |   backend/app/services/custom_connector_service.py
             |   backend/app/core/react_tools/custom_connector_client.py
             |   backend/app/services/openapi_importer_service.py
             |
             +-- Provider and generic execution paths
             |   backend/app/core/providers/base_provider.py
             |   backend/app/core/providers/registry.py
             |   backend/app/core/external_tool_bus.py
             |   backend/app/core/generic_api_executor.py
             |   backend/app/core/production_connector.py
             |
             +-- Events/webhooks/recovery
                 backend/app/api/webhooks.py
                 backend/app/services/webhook_service.py
                 backend/app/services/webhook_processor.py
                 backend/app/services/webhook_ordering_service.py
                 backend/app/services/webhook_action_processor.py
                 backend/app/services/outbound_webhook_service.py

The Integration Platform supplies connections, schema/data-location metadata, permissions, capability descriptions, health and operations to the separate Agent project. It does not decide how to resolve a customer ticket or what to say.

### 2.1 Existing database models/tables

All following models are defined in backend/database/models/integration.py:

| Model/table | Existing role | Decision |
|---|---|---|
| Integration / integrations | Tenant provider identity, type, status, encrypted credential field, settings, last sync, timestamps | Natural canonical registry row; extend first |
| SuperglueTenantAccount / superglue_tenant_accounts | One tenant-scoped Superglue service account, encrypted key, unique company constraint | Preserve encryption and RLS |
| RESTConnector / rest_connectors | Custom REST config linked to Integration | Preserve; fix secret handling and SSRF |
| WebhookIntegration / webhook_integrations | Tenant webhook configuration linked to Integration | Reuse for provider subscriptions where suitable |
| MCPConnection / mcp_connections | Tenant MCP URL, encrypted token and capability list | Reconcile with canonical Integration lifecycle |
| DBConnection / db_connections | Encrypted DB config, read-only flag, status and schema metadata | Preserve; enrich sanitized metadata carefully |
| EventBuffer / event_buffer | Tenant-scoped event buffer | Reuse where suitable; no duplicate queue |
| ErrorLog / error_log | Tenant-scoped error records | Reuse with safe integration error details |
| AuditTrail / audit_trail | Tenant-scoped actor/action/resource audit | Reuse for integration lifecycle and operations |
| OutgoingWebhook / outgoing_webhooks | Tenant webhook subscription and delivery status | Reuse with event/sync contract |

Related durable operation records include superglue_call_queue and ticket_tool_executions. Preserve their tenant scope, encrypted queued input and idempotency behavior.

### 2.2 Existing service and API ownership

| Responsibility | Existing owner | Finding |
|---|---|---|
| Integration CRUD, credential lookup and basic test | backend/app/services/integration_service.py | Reuse; status contract needs strengthening |
| Main integration API, health, disconnect, custom REST and OpenAPI endpoints | backend/app/api/integrations.py | Registered in backend/app/main.py |
| Superglue system connect/list/get/verify/delete and OAuth | backend/app/api/superglue_systems.py | Registered in backend/app/main.py |
| Tenant Superglue service account | backend/app/core/superglue_tenant_accounts.py | Encrypted key and tenant-isolation foundation |
| Superglue execution, queue, recovery, systems and schema calls | backend/app/core/superglue_client.py | Keep behind a PARWA-owned adapter boundary |
| CRM Analyser call, polling and ticket collection | backend/app/core/crm_analyser_client.py | Explicit endpoint/key config; not a full data inventory today |
| Provider catalogue | backend/app/core/integration_catalog.py | 40 prebuilt provider definitions in 10 populated categories |
| Provider abstraction/registry | backend/app/core/providers/base_provider.py and registry.py | Existing base is mainly communication/payment shaped, not a universal data connector |
| Generic execution | external_tool_bus.py, generic_api_executor.py, production_connector.py | Parallel abstractions to reconcile, not replace blindly |
| Custom REST and OpenAPI | custom_connector_service.py, custom_connector_client.py, openapi_importer_service.py | Useful foundation; critical security gaps remain |
| Schema sanitization | backend/app/core/schema_metadata.py | Preserve schema-only behavior; do not cache sample customer rows |
| Webhooks and event handling | backend/app/services/webhook_* and backend/app/api/webhooks.py | Reuse ordering, idempotency, retries and recovery |

backend/app/api/custom_connectors.py defines a second custom connector router but is not included in the inspected backend/app/main.py router registration. It also calls method names absent from the inspected CustomConnectorService. Keep it unregistered until reconciled. The currently registered custom connector/OpenAPI route owner is integrations.py.

## 3. Requirement-versus-existing-code matrix

| Requirement | Existing code | Day 1 assessment | Required treatment |
|---|---|---|---|
| Provider catalogue | integration_catalog.py | Partial: 40 providers; CRM 3, ecommerce 3, helpdesk 4, communication 7, analytics 3, marketing 8, payments 2, shipping 6, dev tools 3, productivity 1 | Keep; add only justified providers and measure capabilities separately from catalogue presence |
| Integration registry | Integration + IntegrationService | Partial | Existing table is canonical starting point; do not create duplicate registry |
| Related connection records | RESTConnector, DBConnection, MCPConnection, WebhookIntegration, SuperglueTenantAccount | Partial | Normalize links, tenant scope and lifecycle transitions |
| Credential protection | encrypt_token in core Integration/DB/Superglue paths | Partial; custom connector P0 | Custom connector auth config is stored as plaintext JSON in fields named encrypted; encrypt and safely migrate existing values |
| OAuth/API-key/database onboarding | superglue_systems.py, superglue_client.py, IntegrationService | Partial, good foundation | Preserve current OAuth and tenant account flow; verify scopes and requested capabilities |
| Superglue orchestration | superglue_client.py, superglue_tenant_accounts.py, superglue_systems.py | Partial, good tenant controls but split lifecycle | Keep namespacing, encryption, RLS, queue and conservative recovery; add one PARWA-owned lifecycle adapter and verify deployed API/version in staging |
| Universal connector contract | BaseProvider, ProviderRegistry, ExternalToolBus, generic API, Superglue and custom clients | Missing as one contract | Adopt Section 5 and migrate incrementally |
| Custom REST | CustomConnectorService, RESTConnector, custom connector client | Not production safe | Fix plaintext credentials, SSRF, redirects/DNS/IP validation, safe URL joining and capability checks |
| OpenAPI import | OpenAPIImporterService and integrations.py routes | Partial; URL security gap | Use shared SSRF policy, time/size limits, validate parsed server URLs |
| Database/schema discovery | DBConnection, Superglue analyze_db_schema, schema_metadata.py | Partial, useful | Preserve read-only intent and sanitized schema metadata; add version/freshness/refresh handling |
| Business Data Map | No persistent cross-system semantic map found | Missing | Map business entity/field to source, identifier, relationship, source-of-truth, permissions, sensitivity and freshness; metadata only |
| CRM Analyser | crm_analyser_client.py and integrations APIs | Partial | It currently sends bounded ticket information and connected integration names; contacts/deals/orders arrays are empty and counters are zero. Add minimized Data Map/registry context later |
| Integration Planner | Existing recommendation/onboarding logic | Partial | Reconcile recommendation with catalogue, registry, verified capabilities and Data Map; never grant access itself |
| Integration health | Health endpoint, onboarding health and Jarvis service health | Partial; can overstate readiness | Check each tenant connection and each required capability; active flag/token presence is not health proof |
| Events/webhooks | WebhookIntegration, webhook processors, ordering and recovery services | Partial, reusable | Add provider ownership, signature/tenant validation, dedupe, checkpoints and freshness |
| Synchronization | Integration.last_sync plus webhook/recovery paths | Partial | Standardize per-connection/resource cursor, last success, lag, replay and schema version using existing queues |
| Audit/observability | AuditTrail, ErrorLog, circuit breakers, rate limiter and webhook recovery | Partial | Normalize lifecycle, auth, discovery, health and sync events; never log secrets or unnecessary customer data |
| Tenant isolation | company_id scoping, RLS and tenant namespaced tools | Good foundation; cross-path proof needed | Test every registry/connection/map/event/health/operation path across tenants |
| CI/live tests | .github/workflows/ci.yml and mocked suites | Partial | Existing CI uses hosted Ubuntu but does not push-trigger on two; add that branch. Current CI is not live CRM/Superglue testing; add opt-in staging workflow later |

## 4. Priority findings and production blockers

### P0 — Plaintext custom connector credentials

custom_connector_service.py serializes auth_config directly with JSON into Integration.credentials_encrypted and RESTConnector.auth_config_encrypted during create/update; the runtime client parses plaintext JSON. Masked API responses are not encryption.

**Required:** encrypt on write, decrypt only inside trusted execution, re-encrypt/backfill existing records safely, and remove plaintext fallback only after migration is verified. Never log or return credentials.

### P0 — SSRF through custom connector and OpenAPI URLs

The custom connector validates only an http/https prefix. User-controlled test endpoints, base URLs, action paths and OpenAPI spec URLs can reach unsafe destinations.

**Required shared outbound policy:** prefer HTTPS; reject unsupported schemes/ports; resolve DNS at request time and block loopback/private/link-local/multicast/reserved/metadata IPs; disable redirects or revalidate every hop; safe-join paths and reject host/scheme override; apply timeouts/response-size limits; use the same policy for test, runtime and OpenAPI import.

### Other P1/P2 findings

- Generic disconnect can mark a row disconnected even when cleanup fails; ordinary delete can bypass remote revoke; the Superglue-specific path is more cautious. Use one retryable lifecycle and retain disconnect_pending/revocation_failed until cleanup is confirmed.
- The unregistered custom_connectors.py router has stale service method calls; do not register until reconciled.
- Some paths infer healthy/active from local status or credential presence. Verify every required capability independently.
- Same provider may be accessed through direct adapters, Superglue, CRMBridge and custom REST; establish one resolution/capability policy and migrate gradually.
- Existing data-fetch path review found a Pipedrive API token in a URL query and Salesforce SOQL built by direct customer-field interpolation. Treat these as provider-access security follow-ups: move tokens to supported secure auth and safely escape/parameterize query values.
- No cross-system semantic Data Map or truthful per-tenant capability-health record exists yet.
- Previous source review found credential-shaped values in scripts/tests. Credential owners must establish whether they are live and rotate/remove any real secrets; do not print or run those scripts until checked.

## 5. Standard Integration and Connector Capability Contract v1

This is the target contract for Days 2–5. It is provider-neutral and capability-based. Providers expose only operations they genuinely support; unsupported capabilities must be explicit, never simulated.

### 5.1 Identity and tenancy

Every record and operation belongs to company_id and a local integration_id. The core descriptor contains:

- integration_id: stable PARWA ID for this tenant's provider instance.
- company_id: tenant derived and verified from authenticated server context.
- provider_key and provider_category: stable catalogue identity and category.
- connection_kind: oauth2, api_key, basic_auth, database, mcp, webhook or custom.
- external_connection_id: provider/Superglue identifier; not an authorization boundary.
- config_version: monotonic version for config/schema/capability changes.

Secrets are never fields in public responses. Expose credential status/reference and granted scope names only, never raw keys/tokens/passwords.

### 5.2 Canonical connection lifecycle

Primary states:

draft → authorization_pending → connected_unverified → verifying → verified → healthy

Recovery/degraded states:

degraded, reauthorization_required, disconnect_pending, revocation_failed, error, disconnected

Rules:

1. connected_unverified means a provider connection/credential exists; it is not ready.
2. verified requires auth validation and evidence for all capabilities required by the connection plan.
3. healthy requires recent successful capability checks within the configured freshness window.
4. degraded means one or more required capabilities fail or become stale; optional capabilities may remain usable under policy.
5. Expired/revoked OAuth becomes reauthorization_required.
6. Disconnect begins at disconnect_pending. Only verified remote revoke/delete and local cleanup can produce disconnected.
7. Failed remote cleanup remains disconnect_pending or revocation_failed and can be retried. Do not report success prematurely.
8. Map legacy active to connected_unverified until there is capability evidence; never automatically equate active with healthy.

| Transition | Required evidence |
|---|---|
| draft → authorization_pending | Valid connection plan and admin consent/API credential step |
| authorization_pending → connected_unverified | Provider connection created or credentials stored securely |
| connected_unverified → verifying | Verification job starts |
| verifying → verified | Auth and all required declared capabilities pass |
| verifying → degraded/error | A required check fails with classified error |
| verified → healthy | Fresh capability checks pass |
| healthy → degraded | Required capability fails or schema/permission changes |
| healthy/degraded → reauthorization_required | Token expired/revoked or required scope missing |
| connected state → disconnect_pending | User/admin/policy requests disconnect |
| disconnect_pending → disconnected | Remote revoke/delete and local cleanup verified |
| disconnect_pending → revocation_failed | Remote cleanup fails; retry is recorded |
| revocation_failed → disconnect_pending | Retry begins |

### 5.3 Capability descriptor

Each integration declares stable, resource-scoped capability IDs. Example:

    capability_id: orders.search
    resource: orders
    operation: search
    supported: true
    access: read_only
    required_scopes: [orders:read]
    risk_class: low
    supports_idempotency: false
    supports_webhooks: false
    verification_method: provider_read_probe
    last_verified_at: timestamp

Operation families: discovery (resources/schema/capabilities); data read/search/bounded list; explicit create/update/delete; event subscribe/verify/receive; lifecycle health/auth refresh/disconnect. Category or provider presence does not prove that an operation is supported.

### 5.4 Common operation request and result

Required request fields: operation_id, correlation_id, tenant context, integration_id, capability_id, resource, operation, validated input, idempotency_key where applicable and requested_at. Tenant identity is derived/verified by the server, not trusted from the payload.

Required result fields: operation_id, integration_id, status, safe provider request ID if available, sanitized data, stable error code, started_at and completed_at. Result states: succeeded, failed, pending, unknown. Stable errors include AUTH_EXPIRED, SCOPE_MISSING, RATE_LIMITED, TIMEOUT, PROVIDER_UNAVAILABLE, SCHEMA_CHANGED, PERMISSION_DENIED, VALIDATION_FAILED and UNSUPPORTED_CAPABILITY.

Rules: validate tenant ownership, declared/verified capability, permissions and input schema before execution; reject undeclared fields; require idempotency for supported mutations; encrypt queued sensitive inputs; do not log raw payloads/secrets. A timeout after a possible write is unknown/ambiguous and must not be automatically replayed.

### 5.5 Health snapshot

Health is per tenant connection and per required capability, not a generic provider ping. Record connection_status, checked_at, auth_status, per-capability status, last_success_at, latency_ms, sanitized error_code, schema_version and data_freshness/checkpoint. A working read with a failing write must show read healthy and write degraded, not one green overall state.

### 5.6 Schema and Business Data Map record

Store structural metadata by default: resource/table, field/type, identifiers, relationships, source location, access capability, permission and sensitivity. Do not copy sample customer rows.

Each map entry includes company_id, business entity/field, integration_id/provider_key, source type and locator, entity/join keys, relationship, source-of-truth rule/rank, required capability/scope, sensitivity classification, discovery timestamp, schema version, freshness, confidence and conflict/ambiguity state. This is a metadata map, not a shadow copy of source customer/order/ticket/payment data.

### 5.7 Provider adapter boundary

A PARWA-owned adapter wraps Superglue and direct providers. Minimum contract:

| Method | Responsibility |
|---|---|
| describe() | Provider identity, category, connection kinds, resources and declared capabilities |
| validate_config(config) | Validate shape without exposing or persisting raw values |
| connect(context, config) | Establish connection or start consent flow |
| verify(context) | Verify auth and requested capabilities, with evidence per capability |
| discover(context, scope) | Return sanitized resource/schema/capability metadata |
| execute(context, capability_id, input, idempotency_key) | Execute one declared, authorized capability and return standard result |
| health(context, capabilities) | Return per-capability health snapshot |
| subscribe_events(context, events) | Register provider events or explicitly report unsupported |
| disconnect(context) | Revoke/delete remote access and report retryable cleanup result |

Unsupported operations return UNSUPPORTED_CAPABILITY. Do not silently fall back to another provider or broader access. Superglue is one adapter implementation, not the domain contract.

### 5.8 Security invariants

Tenant scope on every query; least-privilege OAuth scopes; encrypted credentials; read-only database access by default; shared SSRF-safe URL policy; explicit capability allowlists; idempotency and ambiguous-write protection; safe audit events. Agent/product policies decide which support action is appropriate; the Integration Platform enforces connection permissions and technical execution safeguards only.

## 6. CRM Analyser and Integration Planner

CRM Analyser recommends; it does not connect providers or grant permissions. Today the client sends a bounded tenant ticket snapshot and existing integration names, submits an external analysis request and polls for a work order. Contacts/deals/orders arrays are empty and data profile counters are zero, so it is not yet a comprehensive database inventory.

Planner responsibilities:

1. Validate and normalize recommendations.
2. Match recommendations to provider catalogue keys/categories.
3. Compare them with tenant integrations and verified capabilities.
4. Classify provider_missing, connection_missing, reauthorization_required, capability_missing, schema_unknown or healthy.
5. Produce provider, required capabilities, reason/evidence, scopes and admin-consent requirement.
6. Never grant access or create credentials solely because the analyser recommended it.
7. Reconcile again after connection and schema discovery.

Later, pass a privacy-minimized Data Map summary to the analyser. Connected providers remain the source of truth.

## 7. Tests, baseline and CI

Relevant existing tests:

- backend/tests/unit/test_integration_service_oauth_credentials.py
- backend/tests/unit/test_superglue_credentials_env_only.py
- backend/tests/unit/test_superglue_schema_discovery_contract.py
- backend/tests/unit/test_superglue_tenant_account_contract.py
- backend/tests/unit/test_superglue_tenant_credential_isolation.py
- backend/tests/unit/test_crm_analyser_payload_contract.py
- backend/app/tests/test_superglue_client.py
- backend/app/tests/test_superglue_db_persistence.py
- backend/app/tests/test_superglue_tool_generator.py
- backend/app/tests/test_superglue_verify.py
- backend/app/tests/test_superglue_integration.py

Local baseline recorded 2026-11-29 using system Python 3.13.5. The bundled Python 3.12 virtualenv points to an unavailable interpreter, so the exact pinned environment is not reproduced.

| Selection | Passed | Failed | Explanation |
|---|---:|---:|---|
| Focused registry/OAuth/credential/tenant/schema/CRM payload contracts | 31 | 2 | Missing python-jose (jose) while importing API modules |
| Superglue client/queue/tool generator/verification/integration | 75 | 7 | 3 need live Superglue token (client fails closed as designed); 1 stale expectation conflicts with secret-free tenant tool payload; 1 expects old CRM system constant; 2 need structlog |
| **Combined recorded baseline** | **106** | **9** | Not a clean full-suite pass; no live provider request |

No CRM Analyser, Superglue or third-party API was contacted from local terminal; no mutating provider call was attempted. The 3 credential-dependent failures do not prove the production Superglue service is offline.

The existing .github/workflows/ci.yml runs on hosted Ubuntu, installs Python 3.12 and Rust, checks SQLite/PostgreSQL migrations and RLS, then runs backend lint/tests and frontend checks. Push triggers include main, security/**, fix/**, feat/** and chore/**, but not two. Day 1 adds two to the push list so this branch's next push invokes existing CI. Pull requests still target main and are unchanged. This CI uses fake service credentials; it is not a live CRM Analyser/Superglue/provider sandbox test. A separate protected, opt-in staging workflow is a later deliverable.

## 8. Decisions for Days 2–5

1. No second registry: start from Integration and related existing records.
2. No central copy of provider customer/order/ticket/payment data: store only connection/schema/map metadata and minimum operational state.
3. Capability, not provider presence, is the unit of readiness.
4. CRM Analyser recommends; PARWA planner reconciles; company admin authorizes access.
5. Keep Superglue behind a replaceable PARWA adapter.
6. Custom connector plaintext credentials and SSRF are production blockers.
7. Reuse existing webhook/event/idempotency/retry/audit infrastructure.
8. Health must be tenant-connection- and capability-specific.
9. Frontend and Agent behavior remain separate projects.
10. Grow provider coverage through the common contract; catalogue presence is not capability proof.

## 9. Day 1 sign-off checklist

- [x] Read CLAUDE.md and AGENTS.md from branch two.
- [x] Verify branch two HEAD and restore the matching source archive.
- [x] Map integration models, services, routes and database tables.
- [x] Audit Superglue tenant accounts, client, connection and recovery paths.
- [x] Audit CRM Analyser request, polling, payload and onboarding path.
- [x] Audit schema discovery, custom REST and OpenAPI paths.
- [x] Audit encryption, tenant isolation, scopes and permissions.
- [x] Audit relevant test suites and GitHub Actions configuration.
- [x] Produce requirement matrix and actual file map.
- [x] Define canonical lifecycle and provider-neutral connector/capability contract.
- [x] Establish source-first review rules in CLAUDE.md: inspect real modules, trace execution and callers, and review test coverage before changes.
- [ ] Live CRM Analyser/Superglue/provider tests — moved to the secured staging workflow, not required for this static Day 1 audit.

**Day 1 result:** Tasks 1.1–1.8 and the Day 1 audit/design deliverables are complete. The source-first review method is the ongoing audit standard; no generated graph is required. No application source code was rewritten or changed during Day 1.
