# PARWA — Current State

## Current verified work — CRM Analyser + Superglue integration readiness (2026-12-11)

- Authorized working branch: `two`. All implementation changes were made on this branch; `main` was not modified, and no extra branch or worktree was created.
- CRM Analyser remains a separate service and was not modified. The latest live synthetic contract check passed: 7 synthetic tickets analysed, 5 integration recommendations, 4 structured data requirements, 3 database requirements, and 10 knowledge/policy gaps. Expected integration categories were covered.
- PARWA preserves CRM Analyser's structured requirements, evidence references, fields, access mode, freshness, dependencies, confidence, and limitations. Vendor-less custom recommendations continue to route to the existing Superglue custom-provider form.
- CRM-first onboarding now includes supported CRM and helpdesk sources. HubSpot, Zendesk, Freshdesk, and Intercom are available in the first-step catalogue; a verified Intercom connection is recognized as a valid support-system source.
- The wider catalogue remains gated until PARWA has explicit verification evidence for a CRM/support source and CRM Analyser has settled. An Analyzer failure reveals the wider catalogue as a fallback. A legacy `active` label alone never proves a connection.
- Knowledge/policy requirements support linking completed, tenant-owned documents with parsed chunks. Cross-tenant, processing, and empty-chunk documents are rejected. A link is traceability only; it does not automatically satisfy the requirement or verify document contents.
- Database requirements match only the requested database type and require all requested fields to coexist on the same entity. Schema discovery does not prove write permission or data freshness. Database connectors remain read-only.
- CI run `48759647241` on implementation commit `6c2766f9d6ccaec51e724864f435406358325ff9`: PASS. Backend unit tests, security regression suite, SQLite/PostgreSQL migrations, Rust build, flake8, Superglue client contracts, action-safety API tests, disconnect cleanup, Redis image smoke, frontend lint/type-check/build/unit tests and browser smoke all passed. The general CI workflow skipped the unrelated full agent-pipeline and live API phases; the dedicated integration workflow below exercises CRM Analyser and Superglue.
- Browser Backend E2E run `48759647281`: PASS, all 8 browser tests passed, including CRM-first gating, delayed analysis, Analyzer-error fallback, native helpdesk discovery/Intercom unlock, provider lifecycle, and knowledge-document linking.
- Live integration readiness run `48758352536`: PARTIAL / BLOCKED. Credential preflight and CRM Analyser runtime configuration passed; Superglue system/tool/auth-method checks passed; OSS tenant namespace-resolution probe passed; isolated CRM Analyser/Superglue checks passed. CRM Analyser phase 0 and phase 2 passed.
- The same live run's PARWA provider lifecycle check correctly remained blocked: Superglue completed the run but did not expose the provider step's HTTP status, and the run-results lookup returned no stored evidence. Do not relax the explicit-2xx verification guard.
- Superglue's OSS namespace test proves tenant-prefixed system/tool resolution, not separate API-key principals or Enterprise service accounts. PARWA's own tenant authorization remains the application access-control boundary.
- To unblock live provider verification, an organization admin must enable **Store run results** under Superglue Settings → Runs, or Settings → Organization on deployments exposing the older menu. It is off by default and only retains results for runs started after enabling it. If the OSS deployment has no such setting, upgrade/configure the runtime to return full step results or HTTP response metadata. Then rerun the live provider lifecycle workflow.
- Runtime limitations remain explicit: OAuth-only providers are unavailable on the current OSS runtime and are blocked rather than falsely connected; provider-specific write permissions and data freshness remain unverified until separately evidenced.
- The live integration workflow's path filters no longer run expensive Superglue/CRM checks for dashboard-only or E2E-test changes. Backend integration/API changes still trigger the external workflow.
- No Builder Agent credits, customer records, payments, or live messages were used. No separate LLM API key was required.

Older entries below are historical snapshots; this section is the current integration-work status.


**Last verified:** 2026-12-10 (integration requirements checklist; see current section below)

## Superglue tool layer (NEW — task 36, live-verified)
- GENERIC tool factory: `scripts/tool_factory.py` (any spec → any tenant)
- Payments preset (8 Razorpay tools, creds-as-inputs) deployed for
  `acme-payments-demo`; credential-free matrix 9/9 PASS
- SELF-EXTENSION proven: `gadgethub-demo` got `warranty-status-check`
  designed by Mistral (Superglue LLM lane) + created + verified with real data
- One-command proof: `python3 scripts/production_e2e_test.py` → ALL PASS
- ONLY remaining gap: real Razorpay keys (creds are tool INPUTS — no redeploy)
- Key Superglue behavior: failed steps are invisible to transforms/outputTransform;
  failure diagnostics live in run response `stepResults[]` only


**Last verified:** 2026-09-03 16:00 UTC

## Git
- Current authorized branch: `two` (current integration work); `main` was not modified.
- Current integration implementation commit: `eed5ead81d204eb53b64293b7afeeb4bddff4fbd`.
- The older `production-readiness-fixes` snapshot and uncommitted-work note below are historical, not the current checkout.

## Database (Supabase — source of truth)
- PostgreSQL via Supabase; 156 tables (matches 38 model modules under
  `backend/database/models/`, all now imported by `alembic/env.py`)
- RLS enabled on all 156 public tables (verified 2026-06-24)
- **BLOCKER for deploy: Supabase credentials expired** (see repo worklog).
  Rotate SUPABASE_URL / service keys before any deployment.

## Billing
- **Paddle FULLY removed** — 0 active Paddle imports/SDK usage in the codebase.
  Razorpay is the ONLY billing provider.
  - Legacy `paddle_*` DB columns/tables are kept for compat and now store Razorpay IDs
  - `PaddleOperationError` survives only as a never-raised compat shim
  - Overage charges are DB-managed: recorded → next Razorpay invoice cycle;
    retry path is DB-only (no provider auto-charge), retries exhausted → "dead" + error log

## Redis + Celery (in use)
- Broker/backend on Redis; 33 task modules; beat schedule active
- 8 queues: `parwa_default, ai_heavy, ai_light, email, webhook, analytics, training, parwa_dlq`
  (x-dead-letter-exchange → `parwa_dlq`, acks_late + reject_on_worker_lost)
- Worker entry (`backend/worker/main.py`) and `backend/Dockerfile.celery` now consume
  ALL 8 queues (was `default,dead_letter` → silent starvation)
- Residual risk: ~51 task decorators in `app/tasks/` still declare `queue="default"`
  (and a few `queue="billing"`) — names not in `QUEUE_NAMES`; needs an audit

## Auth / Security
- `is_token_revoked()` (jwt_auth.py) now fails CLOSED in production on Redis
  errors, softened by a 60s in-process last-known-good jti cache; dev/test
  still fails open. Deny path = same 401 flow as blacklist hit.

## Rust parwa_core
- Source exists (`backend/parwa_core/`, maturin/pyo3) but NOT compiled —
  no .so in repo. Pure-Python fallbacks in `parwa_core_bridge.py` are active
  (functional but slower). `backend/Dockerfile.celery` builds it for the
  worker image; backend image skips by default (`SKIP_RUST_BUILD=true`).
  Run `maturin develop --release` before performance-sensitive deploys.

## Infra
- `infra/docker/mcp.Dockerfile` fixed: builds from repo root against
  `backend/requirements.txt`, python 3.12 (matches backend), copies
  `mcp_server/` + `backend/` (MCP delegates to backend modules)
- MCP `BACKEND_URL` default corrected to `http://localhost:8000`
  (matches .env.example) across all 15 mcp_server files
- AI Wiki is DB-backed (`ai_wiki_entries` model; in-memory fallback remains)

## Known Limitations
- Supabase creds expired (BLOCKER above)
- Top-level `tests/` suites (192 unit + 12 integration + infra/production/e2e)
  are NOT wired into `.github/workflows/ci.yml` — only backend tests run in CI
- Rust parwa_core uncompiled (fallbacks active)
- Task-decorator queue names audit pending (see Redis + Celery above)

## Deployment status (2026-10-29)
- Security hardening (RLS + view security_invoker) ships as migration 042 and
  self-applies on every deploy via lifespan `alembic upgrade head`.
- Commit identity fixed for Vercel deployment (was sandbox placeholder).
- Remaining owner action: Supabase project active + DATABASE_URL set on the
  hosting platform (Render/Vercel) for the backend to boot and self-heal.

## Ticket-driven lifecycle (proven live, task 40)
- New ticket → missing capability → self-extension builds tool → DB stores
  tool inventory + agent ownership + origin ticket → later tickets reuse
  from DB. Demo: scripts/ticket_to_tool_demo.py → ALL PASS on live Superglue.
- Gotchas: sqlite URL must be absolute (4 slashes) or best-effort registry
  silently skips; Superglue list endpoint 404s → use tool_exists(id).

## Novel-capability hardening (task 41)
- Production-ready proven on 4 NEVER-seen capabilities: 4/4 tools live,
  verified, registered; write→approval gate; reuse path OK.
- New: universal fallback template (any capability), risk param on
  extend_toolset, repair shape guard. Unknown capability no longer
  dead-ends or borrows wrong-domain templates.

## Daily Learning Loop (task 45, 2026-10-30)
- Memory: db/learning.db (committed) + scripts/learning_loop.py (stdlib,
  zero deps). Commands: briefing / add-lesson / add-gap / decide /
  log-day / start-done-drop-gap / export / selfcheck.
- Ritual: ONE long session daily — briefing -> build -> write-back
  (log-day never skipped) -> commit. Receipts make "improve day by day"
  provable, not a slogan.
- Seeded with real history: 7 rules, 8 open gaps (P1 = Supabase creds
  rotation), 3 decisions.
- Selfcheck 17/17 PASS; edge battery PASS.

## HumanReplacement loop (task 46, 2026-11-01) — CLOSED END-TO-END
- The ticket flow is now: AI gives up → mistake noted in AI wiki
  (unsolved, with the escalation ask) → request pushed to the tenant's
  CRM → CRM human solves it there → resolution webhook applies via
  CRMResolutionService → wiki note upgraded (solved_after_failure) →
  next identical ticket solved by AI from memory.
- Notifications follow "one escalation, one ring": tenant CRM connected
  → CRM tells its humans (PARWA agent email skipped). No CRM → PARWA
  email+in-app stays (only channel). awaiting_client nudges go through
  the CRM thread; email only as fallback.
- Self-check: backend/tests/test_humanreplacement_loop.py (stdlib
  assert, runs anywhere) — 5/5 PASS.
- Gap #10 closed; lesson #9 (snapshot before upsert); day #4 logged.
- NEXT: live test with a real CRM sandbox ticket (webhook → wiki upgrade
  → AI resolves the repeat from memory).

## Integration readiness update (2026-12-11) — CODE AND CI VERIFIED; LIVE PROVIDER BLOCKED
- Work is on branch `two` only. No `main` changes, new branches, or worktrees.
- Implemented CRM Analyser-first catalogue gating: only a PARWA-verified CRM unlocks the wider catalogue, and analysis must settle before the wider choices appear.
- Implemented tenant-scoped knowledge-document linking for knowledge/policy requirements. Only completed documents with parsed chunks owned by the current tenant can be linked. A link remains unverified and does not satisfy the requirement by itself.
- Hardened Superglue provider verification: when step HTTP metadata is absent or has no valid status, PARWA looks up stored run results by run ID; a successful orchestration status alone never verifies credentials. The response now reports result-storage availability.
- Browser E2E fixtures were aligned with the verified-CRM gate and the actual rendered text semantics.
- Added backend API tenant/ready-state coverage for knowledge-document linking and a Superglue empty-HTTP-metadata regression test.

**Verification**
- CI run `48756476235` on the Superglue hardening commit: backend and frontend test jobs passed, including SQLite/PostgreSQL migration checks, Rust build, flake8, backend unit/security suites, Superglue client contracts, action-safety API tests, disconnect cleanup, Redis image smoke, frontend lint/type-check/build/unit tests and browser smoke. Verified source-snapshot upload was still completing when this status was recorded.
- Browser Backend E2E run `48756476281`: PASS. CRM-first catalogue, provider lifecycle UI, reload/disconnect, and knowledge-document linking flow passed.
- Live integration run `48756476413`: Superglue credential preflight, systems/tools/auth-method checks, tenant isolation, CRM Analyser contract, and isolated service checks passed. Provider lifecycle verification remains BLOCKED because the deployed Superglue runtime completed the run but supplied no provider HTTP status or stored result evidence.
- CRM Analyser contract returned 4 structured data requirements, 3 database requirements, and 10 knowledge/policy gaps from synthetic test data.
- No customer records, payments, or messages were used. No Builder Agent credits or separate LLM API key were used.

**Remaining external/product blockers**
- Enable Superglue **Store run results** in Settings → Organization if the deployed runtime supports it, or upgrade the runtime so it returns full step results/HTTP metadata. Then rerun the live provider lifecycle workflow.
- OAuth-only providers remain safely disabled on the current runtime; they need runtime support or a provider-specific OAuth implementation and credentials.
- Write permissions and data freshness remain unverified until provider-specific evidence exists. A verified connection or schema discovery alone does not prove either.
- The integration phase must not be labelled fully production-ready until the live provider verification passes and the remaining provider-specific capability requirements are resolved or explicitly scoped out.
