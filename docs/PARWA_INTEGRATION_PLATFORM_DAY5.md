# PARWA Integration Platform — Day 5

**Goal:** make integration operations dependable enough for the Agent project: consistent provider results, safe retry/recovery behavior, tenant-scoped deduplication, durable execution history, and repeatable sandbox verification.

## 1. Existing architecture retained

Day 5 extends the existing integration architecture rather than introducing a second provider framework:

- ProviderResult is the provider-adapter result contract.
- ToolResult is the canonical result contract exposed by ExternalToolBus.
- ProviderFactory loads tenant-specific provider credentials.
- Superglue supplies tenant-namespaced CRM, commerce, helpdesk, and other workflow tools.
- TicketToolExecution is the durable tenant-scoped idempotency ledger for Agent actions.
- SuperglueCallQueue is the recovery queue for calls interrupted before their result is recorded.
- WebhookEvent stores inbound webhook processing state.

## 2. Reliability and safety changes

### External writes

- _retry_call now defaults to one attempt. A caller must explicitly set retry_safe=True before a transient failure can be replayed.
- SMS, email, and voice sends opt out of automatic retries because a timeout may occur after the provider accepted the operation.
- A provider-path exception no longer falls through to a second environment-variable send path.
- Tenant DB-backed credentials can be used even when process-level environment credentials are absent.
- ProviderResult and ToolResult expose outcome_ambiguous. Provider timeouts and HTTP 5xx responses are not reported as definite non-execution.
- AWS SES SDK support is declared in backend requirements, and SES server-side send errors are classified as ambiguous when delivery may already have been accepted.
- Outbound webhook failures also expose ambiguous outcomes for timeouts and server errors.
- ExternalToolBus webhook delivery uses the shared SSRF-safe HTTPS client, which rejects private destinations, pins DNS-validated addresses, and does not follow redirects or ambient proxies.
- The direct Stripe refund path now uses the Stripe provider adapter, reserves a tenant-scoped TicketToolExecution key before the request, and sends the same provider idempotency key to Stripe. Completed duplicates are suppressed; ambiguous outcomes are retained for manual reconciliation.

### Superglue async operations

- A polled async success now finalizes its durable queue row.
- A terminal provider failure is marked failed in the queue.
- A poll timeout or unavailable run-status endpoint remains marked ambiguous/in-progress for the existing recovery policy; interrupted writes are not automatically replayed.
- The existing safety policy continues to allow automatic recovery only for read-only calls. Interrupted writes require reconciliation.
- Node 5 records ambiguous outcomes as ambiguous in TicketToolExecution and blocks replay of that idempotency key.

### Agent execution history and classification

- The executions endpoint now reads the persistent TicketToolExecution ledger, so completed Agent operations remain visible after temporary queue rows are deleted.
- The endpoint is tenant-scoped and does not return raw/encrypted input payloads or raw provider error bodies.
- Failure to persist an action safety classification is now a server error, not a successful low-risk/read classification.
- A classifier failure without a database session returns a blocking destructive classification rather than read permission.

### Webhook idempotency and tenant isolation

- The uniqueness key is now (company_id, provider, event_id) rather than global (provider, event_id).
- The webhook service scopes duplicate lookups and concurrent-insert recovery to the tenant.
- Provider names are normalized before persistence; event IDs and event types are validated against their database column limits.
- Alembic revision 050_webhook_tenant_idempotency replaces the global unique index with a tenant-scoped unique index.
- Celery webhook workers now pass company_id into event reads and status updates, so an event ID alone cannot make a worker read or modify another tenant's event.

## 3. Provider operation contract

Agent/provider operations should follow these rules:

1. Read-only operations may be retried only when their adapter explicitly opts into safe replay.
2. Mutating operations must reserve a tenant-scoped idempotency key before the external request.
3. A timeout or HTTP 5xx after a write is outcome_ambiguous, not proof that the provider did nothing.
4. An ambiguous write must not be automatically replayed unless the provider guarantees idempotency for that request key.
5. Success must be based on the provider's returned result; an LLM explanation is not provider-side proof.
6. Provider-specific read-after-write verification must use a configured read operation. The generic Superglue tool contract does not invent a readback operation when none is configured.

## 4. Sandbox verification

A separate manually dispatched workflow was added at .github/workflows/integration-sandbox.yml.

It is restricted to branch two and has two safety levels:

- Read-only checks: when the CRM Analyser, Builder, and Superglue secrets are present, it runs scripts/production_e2e_test.py --phase 0.
- Provider connectivity: backend/scripts/provider_sandbox_smoke.py calls configured provider adapters' read-only test_connection methods. It never sends a message, makes a call, creates a payment, or issues a refund. Missing credentials are reported as skipped. Important: most providers do not expose a reliable credential-level sandbox/live distinction, so those checks prove connectivity only. The workflow's require_provider_sandbox gate currently accepts only a Stripe sk_test_ key as verifiable sandbox evidence; a Stripe sk_live_ key is skipped without contacting Stripe.
- Mutating full E2E: disabled by default. It requires both run_mutating_e2e and confirm_demo_tenants; only then is PARWA_E2E_ALLOW_MUTATIONS=true set for the existing production E2E script. That script uses the reserved demo tenant names acme-payments-demo and gadgethub-demo and creates test tools/data.

Reports are uploaded as a workflow artifact. The provider smoke script never prints secrets.

## 5. Verification performed during Day 5

The expanded local targeted set passed **56 tests**, covering external write safety, provider-result ambiguity, Superglue async queue lifecycle, tenant-scoped webhook idempotency and migration index behavior, provider sandbox skip behavior, existing Superglue client contracts, disconnect lifecycle, and OAuth credential handling.

The action-safety/execution-history API contract tests and Node 5 ambiguous-ledger tests are also added to the full CI path. Additional regression tests for direct Stripe refund idempotency and tenant-scoped webhook worker access were added after that 56-test run; they are awaiting GitHub Actions verification and are not included in the 56-test count. Some broader local tests could not be collected because the extracted runtime lacks optional project dependencies (python-jose, structlog, and langgraph); those are installed by GitHub Actions. Full backend/frontend/browser suites are delegated to GitHub Actions.

## 6. Known limitations — do not overclaim

- No live CRM Analyser, Builder, Superglue, or provider sandbox was contacted during this implementation because repository secrets were not available in this local session. The new workflow is ready for a manual run once the corresponding secrets are configured.
- CRM, commerce, and helpdesk CRUD remain tenant-namespaced Superglue tools; Day 5 did not invent native provider adapters for systems that do not yet have one.
- Read-after-write verification remains provider/tool-specific. The existing Node 5 reverse-thinking check is an LLM consistency check, not a substitute for reading the updated record back from the provider.
- Provider connectivity checks verify credentials and read access only. They do not prove write permissions or production delivery.
