# PARWA — Current State

## Current integration work — Superglue and CRM Analyser (2026-12-11)

- Authorized branch: `two`; current code commit: `867f20955a4a15172471fc6885e3e3b304e86f7b`. No changes to `main`, no extra branches or worktrees.
- CRM Analyser remains a separate service. Historical live synthetic contract run `48733993653` passed: 7 synthetic tickets, 5 integration recommendations, 4 structured data requirements, 3 database requirements, and 10 knowledge/policy gaps.
- Historical Superglue systems/tools/authentication and tenant namespace smoke checks passed on live runs including `48733993653`. The latest provider lifecycle check is running under workflow run `48783982369` and uses only the existing `SUPERGLUE_API_URL` and `SUPERGLUE_AUTH_TOKEN`.
- Removed the unrequested archive-token dependency. PARWA uses Superglue's native run and `/v1/runs/{runId}/results` endpoint. Explicit non-2xx status remains a failure. If the OSS runtime omits numeric HTTP status, a successful run plus explicit successful provider request-step evidence is accepted; run success alone is insufficient.
- Removed archive token variables from the backend client, E2E preflight, GitHub Actions workflow, environment examples, and Render blueprint. No extra archive credentials are required.
- Focused mocked test updates and CI run `48784154526` are pending. CI run `48783982409` and Browser Backend E2E run `48783983191` are also in progress for the preceding code commit. Inspect all results before claiming completion.
- The live workflow run `48783982369` has already passed service credential preflight, CRM Analyser runtime credential update, Superglue systems/tools/authentication checks, and tenant namespace isolation. Its PARWA provider lifecycle step is still running. This run also repeated CRM/catalogue/tenant checks unintentionally because the provider-only commit marker was added after it had started; report this honestly.
- Runtime/product limitations remain explicit: OAuth-only providers are unavailable on the current OSS runtime and are blocked rather than falsely connected; provider-specific write permissions, live data freshness, and actual customer database access require separate evidence. Schema discovery alone does not prove write permission or freshness.
- No Builder Agent credits, customer records, payments, or live messages were used. No separate LLM API key was required.

**Current acceptance status:** the archive-token blocker is removed. The integration milestone is not yet signed off: the live provider lifecycle and updated CI/browser checks must finish successfully, and supported-scope limitations must be documented.
 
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

> Historical snapshot (2026-12-11, before the sg-queue archive integration). Superseded by the current verified-work section at the top of this file.

## Integration readiness update (2026-12-11) — CODE AND CI VERIFIED; LIVE PROVIDER BLOCKED — SUPERSEDED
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
- The old **Store run results** recommendation is obsolete. The current archive-only live workflow is blocked because the two GitHub Actions archive secrets are not set under the configured names; see the current section at the top.
- OAuth-only providers remain safely disabled on the current runtime; they need runtime support or a provider-specific OAuth implementation and credentials.
- Write permissions and data freshness remain unverified until provider-specific evidence exists. A verified connection or schema discovery alone does not prove either.
- The integration phase must not be labelled fully production-ready until the live provider verification passes and the remaining provider-specific capability requirements are resolved or explicitly scoped out.


## 2026-12-11 — Remove unrequested archive-token dependency

The user confirmed they have only the Superglue API URL and API key and never requested separate archive credentials. The archive-backed requirement was removed. Provider verification uses Superglue's native run/results API: explicit non-2xx status remains failure; if numeric HTTP metadata is omitted, successful run plus explicit request-step success is accepted as the request-step 2xx signal. Provider-only live workflow uses existing Superglue credentials and skips previously passed CRM/catalogue/tenant checks. New focused CI and provider-only live verification are pending; do not sign off until inspected.
