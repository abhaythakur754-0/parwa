# PARWA Security Audit — Working Tracker

**Baseline branch:** `main`  
**Baseline commit:** `f85afaecd011aa37f0970cad4f04cd81a7b5a0ac`  
**Baseline checked:** 2026-11-26  
**Owner workflow:** direct work on `main`; no unnecessary branches.  
**Handoff rule:** after every successful push to `main`, refresh the existing PARWA Library ZIP from that exact commit before continuing.

## Focused production-security schedule — remaining work only

**Rule:** the seven security checks listed under "Previously completed work carried forward" are CLOSED and excluded from this schedule. They are not tasks, they are not included in the estimate, and they must not be repeated absent a concrete regression or security-sensitive code change. Baseline inventory is complete; no separate stage is allocated to re-auditing it.

| Order | Remaining necessary work | What is included (only unresolved/unverified items) | Estimate | Status |
|---|---|---|---:|---|
| 1 | Finish critical authentication and authorization gaps | Verify the full password → MFA challenge → token issuance flow (C-09); confirm dashboard/API authentication, real token validation, admin/platform-admin boundaries, billing endpoint protection, and RAG tenant scoping (C-01, C-02, C-10, C-11, C-12). Fix only confirmed gaps. | 2–3 hours | COMPLETE |
| 2 | Finish critical secrets, session and infrastructure gaps | Verify production secret fail-closed behavior, refresh-token pepper, MCP token enforcement, CORS fallback, trusted tenant-header handling, OAuth token encryption, PostgreSQL TLS, and whether historical `.env.prod` exposure requires credential rotation (C-04–C-08, C-13–C-15). Do not rework controls already proven effective. | 2–3 hours | CODE + CI COMPLETE — production operational checks remain |
| 3 | Close only high-impact remaining attack paths | Check the still-relevant high-risk items: open redirects, email/OTP verification weaknesses, billing/admin middleware coverage, webhook fail-closed/replay behavior, OAuth URL leakage, billing roles, webhook status/retry authorization, HTML injection, API-key disclosure, chat API auth/rate limits, CSRF where cookie auth applies, mock-login remnants, and workflow tenant-IDOR. Existing completed webhook, onboarding, tenant, and Jarvis fixes are credited—not repeated. | 2–3 hours | **COMPLETE** — exact current `main` SHA `cc929197400062aa21baae4477812bed1b706f01` passed CI run [#2317](https://github.com/abhaythakur754-0/parwa/actions/runs/48065276948); all required jobs and the Security Regression Suite passed. |
| 4 | Complete credential protection and operational sign-off | Preserve the Fernet write-path fixes; migrate confirmed legacy rows only after backup/restore; complete database runtime-role separation, production TLS/proxy verification, and Stage 7 recovery. | External recovery host remains undecided | **PARTIAL** — credential write fixes and CI are complete; RLS repair `055` is deployed/live-verified; main runtime-role split, 25 legacy credential rows, and real backup/restore remain open. |

**Remaining scope:** the original seven checks and Stage 3 high-impact application-code remediation remain closed. The company-table RLS coverage gap is now repaired in production by revision `055`; the remaining work is a safe main-runtime database-role split, C-14 legacy credential migration after proven recovery, actual Stage 7 backup/restore, worker tenant-context verification, and production monitoring/TLS checks. Do not restart the broad historical audit.

### Explicitly out of scope for this focused pass

- Repeating the seven completed checks.
- Re-auditing all 93 historical findings line by line regardless of relevance.
- Low-risk style-only or speculative hardening findings with no meaningful production exploit path; document/defer these.
- Re-running checks solely to create more activity. Re-test only when a concrete code change or regression makes it necessary.

### Completion rule

A task is complete only when the current implementation and its callers are inspected, any real gap is fixed, targeted regression coverage passes, and the relevant CI run for the exact pushed `main` commit is verified. Production sign-off additionally requires deployment/credential checks; a green CI run alone is insufficient. After each push, refresh the existing Library ZIP from that exact commit before proceeding.

## Stage 1 — Baseline and reconciliation

### Repository and CI baseline

- Current `main` at baseline: `f85afaecd011aa37f0970cad4f04cd81a7b5a0ac`.
- Latest CI Pipeline run checked: [run 45792673874](https://github.com/abhaythakur754-0/parwa/actions/runs/45792673874).
- Result: `test-backend`, `test-frontend`, and `Package verified source snapshot` all completed successfully.
- Existing `security_audit_report.md` is dated 2026-05-08 and records **15 Critical, 22 High, 39 Medium, 17 Low (93 historical findings)**. These are historical counts, not a verified current-open count.
- The historical report explicitly excludes Jarvis Control System and Onboarding. Those areas therefore require explicit coverage in the current audit; they are not implicitly cleared by the old report.
- The current CI workflow has a dedicated deterministic security-test step covering outbound webhook URL validation, production security configuration, security headers, and voice recording policy. It also runs broader unit/integration suites. CI green is not a substitute for full production verification.
- Local test execution was not available through the connected GitHub interface in this audit session. No claim is made that tests were run locally.

### Previously completed work carried forward — do not redo

The user has confirmed these seven security checks as already completed. Preserve this progress and verify only where a later change could have affected it:

1. Chat-widget visitor impersonation and cross-tenant protections.
2. Onboarding OTP activation-bypass fix.
3. Sensitive-route middleware exemption fixes.
4. Token revocation checks.
5. Inactive-account authentication checks.
6. Regression tests for those fixes.
7. Docker Redis security check and deployment checklist.

Additional recent security commits already on `main` at the baseline include:

- `514b747` — scope onboarding awareness to authenticated tenant.
- `43bb3b3` — tenant isolation for technique configuration.
- `e785f99` — prevent spoofed Brevo webhook IP checks.
- `f9a958d` — reject future-dated webhook replays.
- `0430dd1` — add required security regression suite.
- `d8182b1`, `70eed45`, `a3c9165` — Jarvis CC admin restriction, session ownership, and command-role enforcement.
- `5ffc3ac` — enforce tenant voice-recording policy.
- `f85afae` — restrict voice configuration changes to admins.

These commits are inventory evidence, not automatic proof that every related historical finding is fully closed.

### Initial verification notes for severity stages

- Production configuration currently contains fail-closed validation for important production secrets. Historical C-06 must be checked against its exact tests and all relevant secret validators before closure.
- Current MFA routes use a temporary MFA session-token flow rather than requiring an ordinary authenticated JWT at the initial MFA step; historical C-09 requires current-flow verification rather than blindly repeating the old fix.
- A potential separate MFA hardening gap was observed: Redis errors appear to permit in-memory pending-session fallback. Confirm exact production behavior and add failure-path regression tests if still present. This is not yet classified as a confirmed exploitable bypass.
- Current security-header middleware and outbound URL validation implementations exist; the corresponding historical findings must be checked against actual callers and regression tests.
- The recent Jarvis and voice commits expand coverage beyond the old audit's stated exclusions.

### Stage 1 outcome

**Stage 1 is complete:** the baseline commit, CI result, historical finding counts, previously completed checks, recent security commits, and audit scope gap are recorded. Severity stages 2–5 will now perform the detailed current-code classification and remediation. No historical finding is counted as currently open without revalidation.

## Stage 2 — Critical findings (in progress)

- **MFA temporary-session storage outage behavior:** confirmed code contradicted its own comment: process-local fallback was used even in production if Redis storage or retrieval failed. Updated `backend/app/api/mfa.py` to fail closed with HTTP 503 when creating a pre-auth MFA session cannot be stored in Redis, and to reject retrieval during Redis failure in production. Non-production fallback remains available.
- Added `backend/tests/unit/test_mfa_session_storage_security.py` with three regression guards for production store failure, production read failure, and non-production fallback preservation. Added it to the required CI Security Regression Suite so the focused checks cannot silently be skipped.
- Local targeted test: `PYTHONPATH=backend python -m pytest backend/tests/unit/test_mfa_session_storage_security.py -q --tb=short --noconftest` — **3 passed** in the isolated source snapshot. The normal repository conftest path was not used because this container lacks the repository's full dependency environment; the focused tests themselves require only the installed pytest runtime.
- **C-09 implementation closed:** password login and Google OAuth for existing MFA-enrolled accounts now return a Redis-backed pre-auth challenge without issuing access/refresh tokens; both Next.js login routes preserve that challenge; TOTP and backup-code verification are tenant-bound and issue the standard bounded token pair only after successful proof; the Next.js MFA proxy writes the resulting tokens to HttpOnly cookies.
- Added `backend/tests/unit/test_mfa_login_enforcement_security.py` and updated the existing MFA client tests for the challenge token and correct endpoints. The focused workflow runs the two backend security contract files plus the MFA store and login integration tests. Both focused jobs passed in run [46104331563](https://github.com/abhaythakur754-0/parwa/actions/runs/46104331563) for commit `8673f264e1e79f4366c49df9a155abc5a5043aee`.
- The dedicated workflow now packages the exact tested source snapshot as an artifact after both focused jobs pass. `ci.yml` ignores changes limited to these MFA security paths so unrelated full-suite work is not repeated; changes outside those paths continue to use the normal CI pipeline.
- **Residual verification boundary:** this closes the code-path defect and its focused regression contracts; production provider/Redis end-to-end smoke testing and the remaining Stage 1 authorization findings are still part of final production sign-off.

## Required workflow for every finding

1. Locate the current implementation on `main` and inspect its callers.
2. Classify it as `FIXED & VERIFIED`, `FIXED — VERIFY REGRESSION`, `PARTIAL`, `OPEN`, `STALE / NOT APPLICABLE`, or `EXTERNAL / OPERATIONAL`.
3. Do not redo completed work; only add missing verification or address regressions.
4. For open findings, make the smallest complete fix and add targeted regression coverage.
5. Run local tests when a real local environment is available; otherwise state the limitation and rely on the appropriate CI verification without claiming local execution.
6. Push directly to `main` only after checks are satisfactory; never create an unnecessary branch.
7. Verify the GitHub Actions run for the exact pushed SHA.
8. Refresh the existing Library ZIP from that exact `main` SHA before starting the next work item.
9. Update this tracker and the audit report with commit and test evidence.

## Post-agent/integration merge rule

When the separate agent/integration work is merged, do not restart this audit. Run the full security regression suite and re-review only security-sensitive changed areas (especially OAuth, tenant isolation, webhook verification/replay, CRM permissions, credential storage, and action authorization), then complete the final production verification stage.

### Stage 2 — Current-code findings and remediation (2026-11-28)

- **C-04 — MCP token enforcement: FIXED; hardening added.** `mcp_server/main.py` applies Bearer authentication to all MCP routes except health/root, uses constant-time comparison, and blocks requests when the production token is absent. The separate `MCPSettings` validator previously checked only presence; it now also rejects placeholders and values shorter than 32 characters in production.
- **C-05 — CORS wildcard fallback: FIXED; explicit wildcard rejected.** Backend and MCP configuration now reject `*` because credentialed CORS is enabled. Backend fallback remains an explicit frontend origin (or localhost on settings failure); MCP fallback remains an empty allowlist.
- **C-06 — production secrets: FIXED & VERIFIED by existing tests.** Production validators cover application/JWT/encryption secrets, MCP token, Redis credentials, and pricing signing key. Existing production-security tests cover missing, weak, and placeholder values; this pass adds MCP-specific coverage.
- **C-07 — historical `.env.prod`: STALE / NOT FOUND IN ACCESSIBLE HISTORY.** No `.env.prod` file is present in the current recursive `main` tree (only `.env.prod.example`), and GitHub's path-specific history for root `.env.prod` returned no commits. This cannot rule out exposure through another repository, fork, branch, or rewritten history. Rotate any real secrets if operators know they were committed or disclosed.
- **C-08 — trusted tenant header: FIXED for the reported header path.** `VariantCheckMiddleware` explicitly ignores `X-Company-ID` and reads the company claim from the Bearer token instead. It decodes that claim without signature verification for variant-limit lookup only; protected route authentication must remain the authorization source.
- **C-13 — PostgreSQL TLS: remediation added.** The database URL helper previously appended `sslmode=require` only when no `sslmode` parameter existed, allowing `sslmode=disable` or `prefer` to downgrade transport. It now forces `require` unless the configured mode is `require`, `verify-ca`, or `verify-full`. Focused tests cover absent, disabled, prefer, and verified modes.
- **C-14 — OAuth token encryption: PARTIAL / DATA MIGRATION OPERATIONAL.** New integration credentials and Google OAuth access/refresh tokens are Fernet-encrypted before persistence. Legacy plaintext JSON is still supported and migrated only when read, so untouched database rows may remain plaintext. A production inventory and one-time migration are required before claiming all historical data is encrypted.
- **C-15 — refresh-token pepper: FIXED & VERIFIED by current configuration.** Production settings reject missing, placeholder, or shorter-than-32-character pepper values; refresh-token hashes use that pepper. The `jwt_auth.py` fail-open warning is stale wording because production settings validation now fails when the pepper is missing. Confirm the deployed `.env.prod`/secret store actually supplies `REFRESH_TOKEN_PEPPER` at final sign-off.

**Stage 2 regression additions:** production-security tests now cover backend/MCP wildcard CORS rejection, strong production MCP token requirements, and PostgreSQL SSL-mode downgrade prevention. Local execution was not performed through the available GitHub interface; CI verification is required before closing Stage 2.
- **C-05 — broad credentialed preview-origin pattern removed:** the backend allowed arbitrary Vercel subdomains through a regex while credentialed CORS was enabled. Preview origins must now be explicitly listed in CORS_ORIGINS.
- **C-06 — placeholder-validation gap:** production templates use long CHANGE_ME_ values. The placeholder detector now rejects underscore/space variants, and tests exercise actual template values.
- **C-08 — variant quota identity hardened:** VariantCheckMiddleware previously decoded company_id from an unverified JWT payload before TenantMiddleware ran. It now runs after TenantMiddleware and reads only the verified request.state.company_id set by tenant/API-key authentication. It never accepts the client X-Company-ID header or unverified token claims.
- **C-04 / C-15 — Kubernetes production secret wiring:** added REFRESH_TOKEN_PEPPER and MCP_AUTH_TOKEN to the secret template and wired required values into backend, worker, and MCP deployments. Worker also receives JWT_SECRET_KEY and DATA_ENCRYPTION_KEY because it loads backend application settings. Operators must replace all CHANGE_ME_ placeholders before deployment.
- **C-15 — Compose production template:** added the required refresh-token pepper to .env.prod.example; backend and worker consume .env.prod through env_file.

- **C-13 — exporter downgrade corrected:** the PostgreSQL exporter bypasses the application SQLAlchemy URL helper, so its Compose connection had remained explicitly set to `sslmode=disable`. It now requests TLS with `sslmode=require`. The PostgreSQL server's TLS listener/certificate and deployed connection must still be confirmed in the target environment.
- **C-14 — controlled legacy migration added:** added an explicit dry-run-first script for all OAuthAccount token fields and Integration credential rows. It aborts on unreadable/corrupt values and only persists changes with an explicit `--apply`; it has not been run against production data.

- **C-13 — Kubernetes workload database URL wiring:** the backend and worker application containers previously received DB_HOST/DB_PASSWORD fields but not DATABASE_URL, which is the setting consumed by the SQLAlchemy database layer. Both now receive the DATABASE_URL key from the parwa-secrets Secret; this prevents an accidental SQLite default in those pods. A manifest regression test covers backend, worker, and MCP.


## Stage 3 — High-impact remaining attack paths (2026-11-28)

### Confirmed gaps fixed in this pass

- **H-03 — email verification enforcement: FIXED for new production registrations.** Production registration no longer creates access/refresh tokens before email verification. Password login, refresh-token rotation, and the authoritative get_current_user dependency reject unverified accounts in production. Google OAuth linking marks the local account verified only after Google tokeninfo has confirmed email_verified=true. The Next.js registration proxy returns successful unverified registration without setting auth cookies. Development/test registration retains fixture behavior. Verification also deletes refresh sessions created before the email was verified. **Residual rollout note:** legacy access tokens minted by older versions for currently unverified accounts may remain usable for up to their existing access-token TTL after verification; account for that short window during rollout.
- **H-21 — MFA rate-limit classification: FIXED.** The actual pre-auth routes /api/auth/mfa/verify and /api/auth/mfa/backup/verify previously fell through to the general POST bucket (100/min). Both the Rust classifier and Python fallback now map the complete /api/auth/mfa/ POST prefix to the strict auth_mfa category (10/min). Because the pre-auth request carries an opaque MFA challenge rather than an email, the Python category is scoped by client IP; per-user MFA lockout remains enforced by the MFA service.
- **H-22 — workflow tenant IDOR: FIXED.** get_gsd_analytics accepted a path company_id and passed it into tenant-scoped state loading without binding it to the authenticated tenant. It now depends on the JWT-derived company ID and rejects mismatches with AuthorizationError, matching neighboring workflow endpoints.

### Current-code verification credited (not reimplemented)

- **H-01:** login/signup use the allowlisted safe-redirect helper; absolute, protocol-relative, encoded and non-allowlisted paths are rejected.
- **H-02:** browser OTP routes proxy to the backend; phone OTP and business-email OTP compare hashed values with the shared constant-time comparator and enforce attempt/expiry limits.
- **H-04 / H-05:** CSP is emitted by the security middleware; admin routes require platform-admin authorization and billing mutation routes require owner/admin roles.
- **H-06:** middleware uses the shared client-IP resolver; checked ingress configuration appends the connecting peer address and Kubernetes NetworkPolicy limits backend ingress to frontend/ingress/monitoring pods. Production proxy topology still needs deployment confirmation.
- **H-07 / H-08 / H-15:** webhook secret checks fail closed, timestamps are required and freshness-checked, and status/retry/list endpoints require platform-admin authorization.
- **H-09 / H-12:** pricing signing key is settings-backed with production validation; Google ID tokens are sent to tokeninfo in a POST body, not a query string.
- **H-13 / H-16 / H-17:** billing mutation roles are enforced; current notification templates HTML-escape user-controlled fields; channel-status requires authentication and returns configured booleans rather than API-key prefixes.
- **H-14:** visitor/company validation and tenant protections are credited from the previously completed chat-widget checks; not repeated.
- **H-18 / H-19:** chat requires authoritative backend-confirmed identity; the Next.js `/api/chat` proxy and backend Jarvis chat endpoints consume a shared Redis-backed per-user budget (10 requests/minute, fail-closed if Redis is unavailable); backend cookie-auth requests enforce Origin/Referer and double-submit CSRF validation, and Next.js middleware enforces exact same-origin metadata for state-changing API requests carrying PARWA auth cookies.
- **H-20:** the historical dashboard mock-login tree is absent from the current source snapshot; current src/app/api/auth login/register routes proxy to the backend and do not mint mock identities.
- **H-11:** MD5 file-integrity usage is deferred unless a concrete security decision is shown to rely on collision resistance; it is not treated as a demonstrated high-impact production exploit in this focused pass.

### Stage 3 regression evidence

- Added backend/tests/unit/test_stage3_high_impact_security.py and included it in the required CI Security Regression Suite. **17 source-contract tests passed locally.**
- Existing focused workflow IDOR and MFA rate-limit source-contract tests: **12 passed** (backend/tests/test_security_day2.py -k 'WorkflowIDORProtection or AuthMFARateLimitClassification').
- py_compile passed for all changed Python modules.
- The broader legacy security test files are stale in places (absolute old paths and assertions against removed dashboard/old route layouts); they were not used as proof of current security. Full backend pytest could not be collected in this local snapshot because structlog is absent; Rust tests could not be run locally because cargo is unavailable. The required CI run for the pushed commit remains the final code verification gate.

**Stage 3 remains in progress until the exact pushed SHA passes CI and the remaining high-impact review is complete.**


### Stage 3 continuation — CSRF origin trust and Google OAuth verification (2026-11-28)

- **H-19 — CSRF origin trust: FIXED.** The Rust `CSRFValidator` and Python fallback previously trusted every HTTPS `*.vercel.app` origin, even when it was not in the configured allowlist. Vercel subdomains share a site boundary, so SameSite=Lax cookies do not make this wildcard safe. Both implementations now require exact configured origins; legitimate preview deployments must be explicitly listed in `CSRF_TRUSTED_ORIGINS` (or the configured CORS-origin fallback). An empty trusted-origin allowlist now fails closed in production rather than allowing all origins. Regression coverage rejects untrusted Vercel Origin and Referer values, accepts explicitly allowlisted previews, and rejects production requests when the allowlist is empty.
- **H-03 — linked Google OAuth verification: tightened.** For an existing linked Google subject, an unverified local account is marked verified only when the tokeninfo-verified Google email exactly matches the current local email. A mismatch is rejected rather than allowing the linked subject to verify a different local email.
- Local checks for this continuation: **19 Stage 3 source-contract tests passed**; combined focused Stage 3 + MFA regression suite **28 passed**; five direct Python CSRF validator cases passed (configured origin, untrusted Vercel Origin, untrusted Vercel Referer, lookalike hostname, explicitly allowlisted Vercel origin); Python compilation passed. Cargo/Rust compilation is unavailable locally in this environment; the Rust build and native runtime regression are required CI gates for this commit.
- Stage 3 remains in progress until the new exact SHA passes required CI and the remaining review is complete.


### Stage 3 continuation — outbound email HTML sanitization (2026-11-28)

- **H-16 — outbound email HTML injection: FIXED.** The branded AI email template rendered `ai_response_html` and quoted inbound email HTML with Jinja `|safe`, and the fallback renderer interpolated these fields directly. Both response and quote HTML are now sanitized before either rendering path. The sanitizer keeps only a small tag allowlist, removes inline styles, decodes HTML entities before validating link schemes, and permits only `http`, `https`, and `mailto` links. The fallback also HTML-escapes customer and agent names and the model label.
- Added regression cases for entity-obfuscated `javascript:`, `data:` links, inline style removal, safe link preservation, and the outbound fallback/template call contract.
- Local checks after these changes: **21 Stage 3 source-contract tests passed**; **141 combined focused Stage 3 + MFA + response-template tests passed**; the complete response-template test file passed **111/111 including the new sanitizer cases**, and the targeted sanitizer class passed **14/14**. Python compilation passed. Rust native compilation remains a CI-only verification in this environment.
- Stage 3 remains in progress until CI succeeds for the exact latest SHA and the remaining audit is complete.


### Stage 3 continuation — shared Jarvis chat rate limiting (2026-11-28)

- **H-18 — authenticated chat cost abuse: FIXED in code.** The Next.js `/api/chat` route previously required authentication but had no rate limit before invoking external LLM providers or creating action tickets. It now calls an authenticated backend limiter before any LLM/action side effect. The backend uses an atomic Redis `INCR` + `EXPIRE` Lua operation with a tenant-scoped key and a 10-request/60-second per-user window. The backend's native Jarvis message and pipeline routes share the same helper. Redis failure returns 503 (fail closed); over-limit requests return 429 with `Retry-After`.
- Added a Next.js regression asserting that a 429 prevents LLM execution, plus backend source-contract tests for the Redis counter and direct backend routes. Local focused suite after this addition: **143 passed** (Stage 3, MFA, and response-template tests); Python compilation passed. Next.js Vitest and full Rust-backed CI remain pending for the latest commit.
- Stage 3 remains in progress until the exact latest SHA passes CI and the remaining audit is complete.


### Stage 3 continuation — shared Jarvis chat rate limiting (2026-11-28)

- **H-18 — authenticated chat cost abuse: FIXED in code.** The Next.js `/api/chat` route previously required authentication but had no rate limit before invoking external LLM providers or creating action tickets. It now calls an authenticated backend limiter before any LLM/action side effect. The backend uses an atomic Redis `INCR` + `EXPIRE` Lua operation with a tenant-scoped key and a 10-request/60-second per-user window. The backend's native Jarvis message and pipeline routes share the same helper. Redis failure returns 503 (fail closed); over-limit requests return 429 with `Retry-After`.
- The Next.js backend proxy now uses the stable production origin before considering a deployment-specific `VERCEL_URL`, so strict exact-origin CSRF validation does not accidentally reject production proxy calls.
- Added a Next.js regression asserting that a 429 prevents LLM execution, plus backend source-contract tests for the Redis counter and direct backend routes. Local focused suite after this addition: **144 passed** (Stage 3, MFA, and response-template tests); Python compilation passed. Next.js Vitest and full Rust-backed CI remain pending for the latest commit.
- Stage 3 remains in progress until the exact latest SHA passes CI and the remaining audit is complete.


### Stage 3 continuation — Next.js cookie-auth CSRF boundary (2026-11-28)

- **H-19 — Next.js BFF CSRF: FIXED in code.** The Next.js middleware previously authenticated cookie-backed API requests but did not validate their Origin/Referer. A hostile sibling `*.vercel.app` site could attempt same-site cross-origin POSTs, even though the backend's own CSRF middleware was strict (the BFF adds its own trusted Origin when proxying). The middleware now checks every state-changing `/api/*` request carrying `parwa_at` or `parwa_rt` and requires exact equality between the source origin and the request origin. It rejects missing, malformed, `null`, lookalike, or sibling-subdomain origins with 403. Bearer-only requests without auth cookies are unaffected; safe methods are unaffected.
- Added dedicated Vitest cases for exact-origin, same-origin Referer fallback, hostile sibling Vercel subdomain, malformed/missing metadata, lookalike hostnames, and port mismatch. Backend Stage 3 source-contract tests cover middleware wiring. Latest local Python focused suite: **146 passed**; new frontend Vitest remains a CI check.
- Stage 3 remains in progress until the latest SHA passes CI and the remaining review is complete.


### Stage 3 continuation — production CSRF configuration fail-closed (2026-11-28)

- The Python bridge previously allowed every origin when the trusted-origin list was empty; the Rust validator had the same development fallback. The bridge now checks production mode before delegating to Rust or Python and rejects all origins when the allowlist is empty. Development behavior remains unchanged. A direct local check confirmed an empty production allowlist returns false; the Stage 3 source-contract suite now includes this guard.
- Latest local focused Python suite after this addition: **147 passed** (Stage 3, MFA, and response-template tests); Python compilation passed. Full CI for the latest commit is pending.


### CI follow-up — frontend test runner correction (2026-11-28)

- The first full CI run for the Next.js CSRF regression reached the frontend unit suite and found the new test imported Vitest, while this repository's configured test runner is Jest. Frontend lint, type-check, build, and chat API regression all passed; 726 existing frontend tests passed. Corrected the new CSRF test to use Jest globals and the Node environment. The latest backend security suite, including the new Python/Rust CSRF and chat limiter checks, passed; Rust compilation passed. A fresh full CI run is required for the corrected test file.


- **CSRF production-mode detection hardening:** the empty-allowlist fail-closed guard now reads the effective Pydantic `ENVIRONMENT` setting (including env-file configuration), not only `os.environ`. If settings cannot be loaded and no explicit non-production mode is available, it defaults to production-safe rejection. Direct local check with `ENVIRONMENT=production` passed.


## Stage 7 — Backup and recovery safety (2026-12-04)

**Status: PARTIAL — backup, integrity, encrypted S3 upload/read-back, and restore safeguards are implemented in source; live off-site operation and an isolated production-like restore are not yet proven.**

### Confirmed production facts
- Supabase project `parwa` is ACTIVE_HEALTHY on PostgreSQL 17.6 and the connected organization is on the Free plan.
- Database size was approximately 35 MB when checked. Supabase Free requires self-managed dumps and off-site storage; it does not receive automatic daily managed backups.
- The current Render workspace contains only `parwa-backend`; no scheduled backup job is deployed there. Production backup runs through the Docker Compose backup container when that stack is deployed.
- The old backup image installed PostgreSQL 16 client tooling against the live PostgreSQL 17 server.
- A logical database dump does not include Supabase Storage objects.

### Source changes and controls
- Backup image uses Alpine 3.23, PostgreSQL 17 client, Bash, and AWS CLI. The container memory cap is raised to 512 MiB for the AWS CLI runtime.
- Runner rejects an undersized `pg_dump` client, serializes concurrent runs with an atomic lock directory, uses `umask 077`, a mode-0700 backup directory, and mode-0600 artifacts.
- Dump and checksum are written to temporary files; gzip is verified before publication. The SHA-256 sidecar records only the portable basename, so it can be checked after copying to another machine.
- When `S3_BUCKET` is configured, the runner uploads both dump and checksum with SSE-S3 (AES256) or SSE-KMS, downloads both objects again, and verifies the compressed dump and matching SHA-256 before publishing the local backup pair. S3 settings are now required by the production Compose backup service; local-only execution is explicitly warned and is not considered production recovery.
- Local rotation retains the configured latest N dumps. Remote retention, bucket versioning, public-access blocking, and lifecycle expiration must be configured on the bucket itself.
- Healthcheck requires a recent, non-empty dump, valid gzip stream, and matching SHA-256 sidecar.
- Restore supports a Supabase `DATABASE_URL`, requires checksum sidecars by default, downloads the checksum sidecar from S3, preserves the dump basename for portable verification, and creates atomic mode-0600 pre-restore snapshots.
- Restore dry-run exits before database commands, app stop/start, pre-restore backup, or S3 download regardless of option order.
- CI Security Regression Suite runs the new Stage 7 tests and existing backup/restore E2E tests.

### Verification performed
- Local tests: **32 passed** across Stage 7 regressions and the existing backup/restore E2E suite. This includes simulated S3 upload + encrypted option flags + remote read-back/checksum verification, plus a simulated S3 download and restore using a portable sidecar.
- `bash -n` / `sh -n` passed for the restore, backup runner and healthcheck scripts. Python test compilation and YAML parsing passed.
- Live production metadata-only inventory found 20 populated `integrations` credential rows with no Fernet prefix; two OAuth rows had empty access/refresh token fields. No credential contents were read or migrated.

### Still required for Stage 7 sign-off
1. Configure an actual private S3 bucket, least-privilege write/read credentials or IAM role, and bucket versioning/lifecycle policy. The current connected account has no bucket configured in this session.
2. Build and run the backup container against live PostgreSQL 17; verify a successful upload/read-back from the real bucket. No real Docker image build or live `pg_dump` was available in this environment.
3. Restore into a separate disposable PostgreSQL 17 database and verify Alembic state, tenant data, RLS, restricted Jarvis role grants, and application smoke tests. Never overwrite production.
4. Back up and restore Supabase Storage objects separately.
5. Record the restore procedure for recreating/resetting custom database-role passwords and validate it in the isolated environment.
6. Only after recoverability is proven, perform the dry-run-first legacy integration credential encryption migration.

No real S3 bucket upload, live dump, Docker build, isolated database restore, or Storage-object restore has been performed. Keep the Stage 7 status PARTIAL and keep legacy credential encryption blocked until those operational checks pass.


## 2026-12-09 — closeout reconciliation

### Application security and CI evidence

- Current repository head: `main` at `cc929197400062aa21baae4477812bed1b706f01`.
- GitHub Actions run [#2317](https://github.com/abhaythakur754-0/parwa/actions/runs/48065276948) completed successfully for that exact SHA. `test-backend`, `test-frontend`, and `Package verified source snapshot` all passed. The required `Run Security Regression Suite` step passed.
- Stage 3 is therefore **COMPLETE**. Do not keep the high-impact code-remediation stage open because a production backup or a credential data migration remains operationally unproven.
- The Render production backend `parwa-backend` is live on commit `65e1df8fafc9a688bf7adb4a8f4959e438ff0716`. A comparison from that commit to current `main` shows the seven later commits changed only backup infrastructure, tests, workflow configuration and documentation; no backend or frontend application source files changed.
- Render's direct environment-variable inventory contains the expected security configuration keys by name, including `ENVIRONMENT`, `DEBUG`, `CSRF_ENABLED`, `CSRF_TRUSTED_ORIGINS`, `CORS_ORIGINS`, `REFRESH_TOKEN_PEPPER`, `DATA_ENCRYPTION_KEY`, `MCP_AUTH_TOKEN`, `REDIS_URL`, `REDIS_PASSWORD`, `JWT_SECRET_KEY`, `SECRET_KEY`, and `DATABASE_URL`. Secret values and origin-list contents were not retrieved; key presence is not proof of their quality.
- Render app-error logs and HTTP 5xx request logs for 2026-12-08 09:00 UTC through 2026-12-09 09:05 UTC returned no entries. This is a narrow operational observation, not a full availability guarantee.
- Live Supabase security checks returned three classes of advisory: the `vector` extension in `public`, mutable `search_path` on 106 functions, and two RLS-enabled tables without policies. Read-only SQL inspection found no `SECURITY DEFINER` functions in the mutable-search-path set; untrusted `anon` and `authenticated` roles cannot CREATE objects in `public` or `app`; and neither role has SELECT, INSERT, UPDATE or DELETE privileges on `public.ghostwriter_drafts` or `public.qa_report_card`. No direct untrusted-role access path was established by these advisor warnings. Treat these as non-blocking cleanup unless the access model changes; do not add blanket policies or mass-rewrite functions just to silence the linter.

### Remaining operational blockers — keep bounded

1. **C-14 legacy integration credential encryption:** the previous metadata-only inventory found 20 populated integration credential rows without the Fernet prefix and two OAuth rows with empty access/refresh-token values. No credential contents were read or migrated. The migration remains blocked until a verified backup and isolated restore are available; then run the existing dry-run-first migration and verify the encrypted-row count without printing credential contents.
2. **Stage 7 backup/recovery:** source controls and simulated S3 tests pass, but no real private S3 upload/read-back, live PostgreSQL dump, isolated PostgreSQL restore, or Supabase Storage object restore has been proven. Keep Stage 7 **PARTIAL** and do not describe a CI mock as a live recovery test.
3. **Production proxy/TLS and credentials:** the Render service is the live backend and its configuration-key names are present, but the effective proxy forwarding chain, deployed database TLS mode, and secret values were not exposed by the read-only audit. Validate these through safe deployment/runtime checks. Rotate any secret only if evidence shows it was exposed or an operator confirms it was disclosed.

That earlier statement is superseded by the 2026-12-09 credential-storage extension below: additional plaintext/weakly encrypted credential paths were confirmed. No credential values or customer data were read, and no production data was modified.


## 2026-12-09 — credential-storage inventory extension (supersedes the earlier C-14 scope)

### Live, metadata-only counts

Read-only aggregate queries were run against the active Supabase project. No credential values were selected, logged or exposed.

| Live field | Populated rows | Fernet-prefixed | Finding |
|---|---:|---:|---|
| `integrations.credentials_encrypted` | 20 | 0 | 20 legacy non-Fernet rows |
| `rest_connectors.auth_config_encrypted` | 4 | 0 | 4 non-Fernet rows |
| `voice_channel_configs.twilio_auth_token_encrypted` | 1 | 0 | 1 legacy custom-XOR/base64 record |
| `oauth_accounts.access_token` / `refresh_token` | 0 populated across 2 rows | — | No OAuth token payload to migrate currently |
| `mfa_secrets.secret_key` | 0 | — | No live MFA secret rows |
| `db_connections.connection_string_encrypted` | 0 | — | No live DB connection credentials |
| `mcp_connections.auth_token_encrypted` | 0 | — | No live MCP token |
| `provider_configurations.credentials` | 0 | — | No populated provider-config credentials |
| `sms_channel_configs.twilio_auth_token_encrypted` | 0 | — | No live SMS channel token |
| `webhook_integrations.secret` / `outgoing_webhooks.secret` | 0 | — | No live webhook secrets |
| `service_configs.api_key_encrypted` / `api_secret_encrypted` | 0 | — | No live service-config secrets |
| `superglue_tenant_accounts.api_key_encrypted` | 0 | — | No live Superglue tenant key |

The one voice-channel value has a 60-character base64 envelope, matching the current legacy implementation's 12-byte nonce plus 32-byte XOR payload. Only its length was queried; no value was read.

### Confirmed source-code issues requiring remediation

- **Custom REST connector credentials:** `backend/app/services/custom_connector_service.py` stores `json.dumps(auth_config)` directly in both `RESTConnector.auth_config_encrypted` and the related `Integration.credentials_encrypted` during create/update. The service and `backend/app/core/react_tools/custom_connector_client.py` read the value with `json.loads`. The live database has four populated REST connector records, none with a Fernet prefix. Correct behavior requires encrypting new writes with the shared Fernet helper and decrypting reads with a narrowly-scoped legacy JSON compatibility/migration path.
- **Voice/SMS channel credential crypto:** `VoiceChannelService._encrypt_credential` and `SMSChannelService._encrypt_credential` use custom XOR with a 12-byte nonce that is not incorporated into the XOR operation; the payload is padded/truncated to 32 bytes and has no authentication tag. On exceptions, the code falls back to base64 encoding. This is not secure authenticated encryption. The active database currently has one voice-channel credential using the legacy 60-character format and zero populated SMS-channel credentials. New writes must use the shared Fernet helper; the one live voice record needs a verified legacy decoder and migration after backup/restore.
- **Migration coverage:** the migration script now covers `Integration`, `RESTConnector`, `OAuthAccount`, `VoiceChannelConfig`, and `SMSChannelConfig`; it supports legacy JSON/Base64-JSON objects and the exact legacy XOR envelope, and aborts on corrupt/unsupported values. It remains dry-run by default and has not been run against production.
- **Non-blocking credential tables:** the current live inventory has no populated MFA, DB-connection, MCP, webhook, SMS-channel, provider-config, service-config or Superglue tenant credentials. Recheck only if these tables gain data or the relevant code changes.

### Additional verification completed

- Stage 7 local regressions: **32/32 passed** against the complete extracted source snapshot.
- OAuth credential migration unit tests: **8/8 passed**.
- Existing SMS encryption behavior tests: **7/7 passed**, but these test round-trip behavior only and do not establish cryptographic strength.
- Shell syntax passed for the backup entrypoint, backup runner, healthcheck and restore script; production Compose YAML parsed successfully and contains the backup service with a 512 MiB limit.
- Supabase connector's database session reports TLS 1.3. This validates the connector-to-Supabase connection only; it does not prove Render backend's live connection settings.
- The active Supabase project currently has **no Storage buckets**, so there are no current Storage objects to copy. If buckets are created later, they require separate object backup.
- The current Render workspace still has only the `parwa-backend` web service; no backup cron/worker is deployed. The local environment has no Docker binary, AWS CLI, AWS credential environment variables, or connected AWS IAM/S3 management tool; no real S3 upload, Docker image build, or isolated restore was performed.
- Source review for this continuation used direct repository file inspection, call-chain tracing, and targeted regression tests. Graphify is not a required prerequisite; the repository workflow now explicitly supports direct source tracing.

### 2026-12-09 — credential write-path code remediation (local verification)

- REST connector create/update now stores Fernet ciphertext in both credential columns; reads support narrow legacy JSON compatibility and mask response secrets.
- Voice/SMS new writes now use authenticated Fernet; a strict legacy XOR decoder remains only for transition and migration.
- Jarvis onboarding writes and reads now fail closed rather than falling back to Base64.
- Local verification: **130 focused tests passed** (99 credential/channel/migration tests using a temporary local Twilio import shim, plus 31 related integration/Superglue credential tests); changed Python files passed `py_compile`. GitHub CI for the new source SHA remains required.
- No production credentials were read, changed, or migrated; migration is blocked until verified backup and isolated restore.

### Updated sign-off boundary

- Stage 3 high-impact attack-path remediation remains **COMPLETE** based on the successful CI run for its tested application source.
- The credential write-path code fixes now have local regression coverage; the broader application-security phase remains **NOT signed off** until CI succeeds for the exact commit, legacy credentials are migrated after backup/restore, and deployed-runtime checks are completed.
- Stage 7 remains **PARTIAL** until the existing backup container is deployed on a confirmed Docker host, real S3 upload/read-back passes, and a restore succeeds in an isolated PostgreSQL 17 target.
- Do not reopen the original seven completed checks or repeat the broad historical audit.


## 2026-12-09 — live tenant-RLS catalog reconciliation

### Additional live findings (read-only metadata queries)

- Supabase is at PostgreSQL 17.6 and Alembic revision `054_jarvis_restricted_storage`. All **188/188** public tables have RLS enabled.
- Of the **163** public tables carrying a `company_id` column, only **6** have all four permissive tenant policies (`SELECT`, `INSERT`, `UPDATE`, `DELETE`). The other **157** had no tenant policy at all. Two other RLS-enabled tables (`ghostwriter_drafts`, `qa_report_card`) have no policy; `qa_report_card` also carries `company_id`.
- The six existing tenant-policy tables are `ai_agent_assignments`, `paddle_reconciliation_reports`, `paddle_webhook_events`, `superglue_call_queue`, `superglue_tenant_accounts`, and `ticket_tool_executions`. Their existing predicates use `company_id` and `app.current_tenant_id()`.
- The two permissive policies for the separate `jarvis_storage_app` role are confined to the `tenant_id`-scoped Jarvis storage tables; they are not company tables and must not be overwritten by the company RLS repair.
- The existing `app.current_tenant_id()` function is not SECURITY DEFINER, but its `search_path` is unset, and public roles currently lack `USAGE` on the `app` schema. `parwa_admin` does not exist in the live database. The `postgres` role has `BYPASSRLS`; the Render service has a `DATABASE_URL` setting, but the secret value and an active backend database session were not inspected, so the exact live application login role was not independently proven in this read-only check.
- `space_worker_heartbeat` currently has zero rows. The dedicated `variant_agent` role is NOBYPASSRLS; the separate Space worker source uses the global ticket-claim query and does not establish a tenant context in `_run_pipeline_sync`. Do not assume that worker path is production-operational; its role-scoped queue-claim and tenant-context contract needs its own verification before it is started.

### Forward-only source repair added locally — awaiting CI/deployment

- Added Alembic revision `055_reconcile_company_id_rls.py`, which discovers every public base/partitioned table with `company_id`, adds any missing `PUBLIC` tenant policies, and refuses to proceed if a broader permissive policy for a non-bypass role could OR around the tenant predicate. It preserves the separate Jarvis `tenant_id` policies.
- The migration pins `app.current_tenant_id()` to `search_path = pg_catalog`, explicitly keeps it SECURITY INVOKER, revokes `CREATE` on schema `app` from `PUBLIC`, and grants only schema `USAGE` needed for the RLS helper. It avoids re-running `ALTER TABLE ENABLE RLS` when RLS is already enabled.
- Added unit regression tests for recognition of existing tenant policies and detection of a broader permissive policy even when a tenant policy also exists. Local result: **6/6 RLS helper tests passed**, and **67/67 focused credential, backup/recovery and RLS tests passed** in the combined run. Migration Python compilation and CI YAML/inline Python compilation passed. A live PostgreSQL migration has not yet been run.
- Extended the CI PostgreSQL migration job to model Supabase's `service_role` as `BYPASSRLS`, create a disposable NOBYPASSRLS probe role, assert the helper is invoker-only with a pinned search path, verify RLS and all four tenant policies on every company table, and prove cross-tenant reads/updates/inserts are denied. The new CI job has not run yet.

### Still not signed off

1. **Main application runtime database role:** the `postgres` role bypasses RLS. Replacing it directly with a NOBYPASSRLS connection would be unsafe without splitting migration/admin access from runtime access and routing all explicit tenant-bypass/system jobs correctly. No Render secret was changed and no role was switched.
2. **Space worker role:** its global queue claim and tenant context must be designed and tested separately; no new broad `variant_agent` policy is being granted.
3. **C-14 and Stage 7:** 25 legacy non-Fernet credential records remain unmigrated. Real backup, private off-site read-back, and isolated PostgreSQL 17 restore remain prerequisites. Hosting provider remains intentionally undecided.
4. **Deployment verification:** revision `055` is not considered complete until the exact commit passes the PostgreSQL CI job, Render deploys the same SHA, and the live Supabase catalog confirms all 163 company tables have tenant policy coverage.


## 2026-12-09 — revision 055 deployment and final CI verification

This section supersedes the earlier same-day note that revision 055 was still awaiting CI/deployment.

### Verified completion

- **Main branch:** commit `23d5ca402109a19e772bb6820169a08bc188a8b3` (`23d5ca4`), direct commit to `main`; no branch was created.
- **CI:** full workflow run [#2388](https://github.com/abhaythakur754-0/parwa/actions/runs/48312593511) completed successfully on the exact SHA. Backend and frontend jobs and exact-SHA source packaging succeeded. Included SQLite and PostgreSQL Alembic migration checks, Rust build, flake8, unit tests, required Security Regression Suite, deterministic full agent-pipeline tests, Superglue contracts, live API/E2E integration, production Redis image smoke test, frontend lint/typecheck/build, Jarvis guard, Vitest, full frontend unit tests, and browser smoke tests.
- **Render:** service deployment `dep-dccleouk1f9s73akv53g` is `live` on the exact same SHA. The deployment log records Alembic migration completion, restricted Jarvis/Vault storage preflight success, Redis initialization, FastAPI application startup complete, and Uvicorn listening on port 10000.
- **Live Supabase schema:** PostgreSQL 17.6, Alembic head `055_reconcile_company_id_rls`. All **188/188** public tables have RLS enabled. All **163/163** public base/partitioned tables with a `company_id` column now have four tenant policies (`SELECT`, `INSERT`, `UPDATE`, `DELETE`). Revision 055 added **628** policies for the 157 tables that previously lacked complete tenant policy coverage.
- **Policy preservation:** the live catalog still contains the two restricted Jarvis `tenant_id` policies and 339 `service_role` policies. There are 652 PUBLIC policies total after the migration. `app.current_tenant_id()` is `SECURITY INVOKER` with `search_path=pg_catalog`; PUBLIC has schema `USAGE` but not `CREATE`.
- The migration changed policy/function/schema metadata and the Alembic revision only. No credential values or customer row contents were read, modified, or migrated. The original seven completed user-identified checks were not reopened.

### Remaining items — explicitly not signed off

1. **Main application runtime database role — OPEN.** Render's current configuration still uses the privileged Supabase `postgres` pooler login; the live role has `BYPASSRLS`. Revision 055 gives the schema correct tenant policies, but this does not provide a database backstop while the backend uses a role that bypasses RLS. Do not replace the connection string blindly: current app startup, migrations, admin/maintenance routines, global schedulers, and workers share database access paths. The separate `variant_agent` role is NOBYPASSRLS but is not a drop-in application role: non-`company_id` tables including `companies`, global templates/checkpoints, billing and queue state currently have service-role-only policies or separate storage policies. A policy/privilege map and a split migration/admin versus runtime connection architecture are required before any role switch. No database role or Render secret was changed.
2. **Space worker — OPEN / not currently proven active.** The live `space_worker_heartbeat` table has zero rows. The worker's global ticket-claim path and `_run_pipeline_sync` do not establish the required company tenant context for the NOBYPASSRLS role. Keep it disabled/unapproved until the claim path, per-tenant processing context, grants, and tests are made consistent.
3. **C-14 credential migration — BLOCKED pending recovery.** Metadata-only inventory: 20 legacy integration credentials, 4 REST connector credentials, and 1 voice credential are not Fernet-prefixed (**25** total). Two OAuth rows have empty access/refresh-token fields; SMS credential fields are empty. No secret values were read. The dry-run-first migration script and Fernet write-path changes are in source and CI, but production rows have not been migrated.
4. **Stage 7 backup and recovery — PARTIAL / external operations.** Backup and restore safeguards and simulated regression tests are in source/CI. No real PostgreSQL 17 dump, private off-site S3 upload/read-back, or isolated PostgreSQL 17 restore has been performed. No bucket/backup runner is configured in the current Render workspace. The user has not chosen a backup host; do not provision infrastructure or migrate C-14 until the real backup and isolated restore are verified.
5. **Production TLS/proxy and monitoring — PARTIAL.** The current session could not independently prove the Render application's effective database TLS mode or full forwarded-proxy chain without exposing secrets. Render startup logs show `sentry_skipped_no_dsn`; Sentry error monitoring is not configured. Do not infer a TLS or monitoring pass from the Supabase connector's own TLS session.
6. **External health probe — not independently verified.** Render reports the deployment as live and the application startup completed, but no independent external HTTP `/health` response was captured in this audit session.

### Sign-off

The **company-table tenant RLS coverage repair is complete and live-verified**, and the exact source commit passed the full CI pipeline. The **entire production security sign-off is still open** for the six operational items above. This is a bounded handoff, not a reason to repeat the original seven checks or restart the historical 93-finding audit.


## 2026-12-09 — transaction-pinned tenant context hook (CI + deployment verified)

- The existing `db_rls.py` hook already propagated the verified tenant context to PostgreSQL, but it rewrote the GUC before every statement and skipped setting it when tenant bypass/no context was active. That made transaction identity changes possible and did not explicitly clear a stale session-level GUC.
- Hardened the existing hook to set `app.current_tenant_id` once per root transaction, including an explicit empty value when no tenant is present or application-level bypass is enabled. The setting is transaction-local and resets on commit/rollback.
- A transaction can transition from empty/bootstrap context to one resolved tenant. Once a non-empty tenant is bound, changing or clearing it before the transaction ends raises instead of silently switching scope.
- Explicitly restricted hook registration to PostgreSQL engines; SQLite and other dialects do not run PostgreSQL-specific `set_config()`.
- Added 9 focused RLS hook tests, fixed hard-coded `/home/z/my-project/parwa` references in the existing tenant-KB isolation tests, and added both suites to the required CI Security Regression Suite.
- Local focused combined result after this commit: **84/84 passed** across RLS hook tests, RLS migration-helper tests, tenant-KB isolation tests, credential encryption/migration tests, and backup/restore regression tests. The exact commit passed CI run [#2411](https://github.com/abhaythakur754-0/parwa/actions/runs/48327249052), and Render deployment `dep-dccmhsuk1f9s73an0nsg` became live on the exact same SHA.
- **Important boundary:** this hook change does not switch Render away from the live `postgres` role (`BYPASSRLS`) and does not close the runtime-role or system/admin-session architecture work. It is groundwork for a later restricted runtime role, not a claim that production request queries are currently being enforced by RLS. The code itself is CI/deployment verified; the restricted-role production switch remains open.


## 2026-12-09 — close ad-hoc SQLAlchemy PostgreSQL engine hook paths (CI + deployment verified)

- Found three additional runtime code areas that construct SQLAlchemy engines outside `database.base.engine`: `app/shared/knowledge_base/vector_search.py` (six short-lived engines), `shared/knowledge_base/vector_search.py` (custom connection-string engine path), and `app/tasks/analytics_tasks.py` (ROI calculation task).
- Registered the same transaction-pinned, fail-closed PostgreSQL RLS hook on each of those ad-hoc engines. Non-PostgreSQL dialects do not register it. This means those connections now bind the ContextVar/thread-local tenant setting for each transaction rather than relying only on SQL `company_id` filters.
- Added two unit checks covering PostgreSQL-only registration and SQLite non-registration; included the new test in the required Security Regression Suite.
- Local focused combined suite after these changes: **86/86 passed**. The exact commit passed full GitHub Actions run [#2420](https://github.com/abhaythakur754-0/parwa/actions/runs/48329494560), including PostgreSQL/SQLite migrations, Flake8, the required security suite, deterministic agent pipeline, Superglue contracts, live API/E2E, production Redis smoke tests, frontend tests and browser smoke tests. Render deployment `dep-dccmn0942hec73epum0g` is live on the exact same SHA. Exact-SHA source packaging artifact was downloaded and integrity-checked.
- **Boundary:** no credentials, database roles, tenant data, or production configuration changed. The main backend is still on the existing BYPASSRLS database login; this closes code paths needed for a future restricted runtime role, not production database-level enforcement today.


## 2026-12-09 — RLS connection inventory and final remaining sign-off boundaries

### Latest code and deployment verification

- **Current code SHA:** `7739b1aa65743aff05c8278a3442ac5e3abd62d5` on `main`, no branch created.
- **GitHub Actions #2420:** [run 48329494560](https://github.com/abhaythakur754-0/parwa/actions/runs/48329494560) completed successfully on the exact SHA. Backend, frontend and source-archive packaging jobs all succeeded.
- **Render:** deployment `dep-dccmn0942hec73epum0g` is `live` on the same exact SHA. Build, migration/startup and runtime logs completed without a new startup failure.
- **Source archive:** exact-SHA artifact `parwa-source-7739b1aa65743aff05c8278a3442ac5e3abd62d5` was downloaded; SHA-256 `abf70953c5a6359da55e3de487ee87c282430a63f9e428d0abfdf22dc0016a85`; ZIP integrity verified.
- The latest code change registers the transaction-pinned RLS hook on the three ad-hoc SQLAlchemy runtime paths (six short-lived vector-search engine creations, the alternate vector store, and ROI analytics). The two PostgreSQL-only/SQLite-negative tests are now in the required security suite.

### Additional read-only checks

- The Supabase critical-severity security advisor query returned **zero critical issues**. Warnings remain: `function_search_path_mutable` and `extension_in_public` (the `vector` extension is in `public`).
- A catalog query found **223 public functions without an explicit function-level search_path** and **zero SECURITY DEFINER functions** among that set; the functions counted by that catalog query are SECURITY INVOKER. The advisor warning count differs from the catalog count. No blanket function rewrite or extension relocation was performed because changing function resolution or moving `vector` without dependency checks could break production. The `anon`, `authenticated`, and `service_role` database roles cannot CREATE objects in `public`, `app`, `extensions`, or `auth`.
- Live Supabase connection inventory showed active Supavisor sessions for `postgres` (four) and the separate `jarvis_storage_login` (two). The `postgres` role has `BYPASSRLS`. Server-side `pg_stat_ssl` observations for Supavisor backend sessions do **not** prove or disprove TLS on the Render-client-to-pooler leg, so effective application TLS still needs independent verification.
- One additional non-SQLAlchemy database path remains in the role-separation map: `app/core/parwa_pipeline/graph_v2.py` creates a long-lived raw `psycopg` connection for LangGraph `PostgresSaver` with autocommit. Checkpoint tables are global and do not carry `company_id`; normal pipeline runs key the checkpoint by `ticket_id`. The ticket resume endpoint validates tenant ownership before acting, but the raw checkpointer has no transaction hook and would need an explicit tenant/role/table-access design before a restricted runtime login can replace `postgres`.
- Debug-only direct `psycopg2` endpoints in `app/api/debug.py` use separate `TEST_SUPABASE_*` settings and a dedicated `SUPABASE_DEBUG_API_KEY` gate; values were not read. These paths need explicit production-disable/allowlist verification during the final deployment hardening.
- External HTTP `/health` was not independently confirmed from the current execution environment (DNS resolution failed there). Render reports the service live and its startup complete; this is not represented as an external probe pass.
- Render logs still indicate Sentry is skipped because no `SENTRY_DSN` is configured.

### Final boundary

The code-level RLS coverage repair, transaction-pinned tenant-context hook, ad-hoc SQLAlchemy hook registration, and exact-SHA CI/deployment checks are complete. The whole PARWA production security sign-off is **still not complete** until:
1. the main runtime database role and privileged migration/system sessions are separated, including the raw LangGraph checkpoint connection;
2. the Space worker has a proven tenant-aware claim and processing contract;
3. 25 existing legacy credential rows are Fernet-migrated only after a real backup and isolated restore;
4. Stage 7 completes a real PostgreSQL 17 backup, private off-site object upload/read-back, and isolated restore;
5. effective Render-to-Supabase TLS, forwarded-proxy settings, debug endpoint disablement, monitoring and an external health probe are independently verified.

No production DB role, Render environment secret, credential value, customer row, backup host, or infrastructure resource was changed as part of this work. Do not call the overall production security audit complete before these remaining gates are closed.

## 2026-12-11 — current production-scope reconciliation and database TLS hardening

### Reconciled current deployment (read-only)

- Current `main` before this change: `4158fcd4315ac6fff6e223bb537eb54c6c3e15b8`; exact-SHA CI run [#2438](https://github.com/abhaythakur754-0/parwa/actions/runs/48621847344) passed backend, frontend, and source packaging jobs.
- The original seven user-confirmed security checks remain closed; they were not repeated.
- The connected Render workspace currently lists only the `parwa-backend` web service. No separate worker or cron service is deployed. The live `space_worker_heartbeat` table has zero rows. The optional Space worker is therefore recorded as **not deployed / outside the current production attack surface**; do not enable it until it has a tenant-safe queue-claim design.
- The Render service's live `healthCheckPath` is blank even though `render.yaml` declares `/health`. No `/health` or `/ready` request entries were returned by the Render request-log query in the inspected seven-day window. The endpoint exists in source, but a live external probe and active Render HTTP health check are **not verified**.
- Render's environment-variable key listing does not include `SENTRY_DSN`; application error monitoring is not configured in that service. No DSN was invented or added.
- Live Supabase role metadata still shows `postgres` as `BYPASSRLS` and `variant_agent` as `NOBYPASSRLS`. The restricted worker role is not a drop-in replacement for the full application. No database role, credential, customer row, or production secret was changed.
- The current Supabase security advisor response contains warnings for mutable function search paths and the `vector` extension in `public`. No mass function rewrite or extension relocation was performed without dependency analysis.

### Source hardening in this commit

- The raw LangGraph `psycopg` checkpointer connection now passes its URL through the existing `_enforce_postgres_sslmode` helper before connecting.
- The two ad-hoc vector-search SQLAlchemy engine paths and the ROI analytics engine path now use the same TLS enforcement helper before creating PostgreSQL connections.
- The debug-only direct Supabase `psycopg2` connections explicitly require TLS as well.
- Added a guard to the existing required production-security test module so these direct connection paths cannot silently bypass TLS enforcement again.

### Local verification for this source change

- `python -m py_compile` passed for all five changed runtime modules and the changed security test module.
- Focused local run (using `--noconftest` because this container does not include the complete repo dependency environment): **50 passed** across production-security config, Space-worker role guard, and backup-runner regression tests.
- This container uses Python 3.13.5 and lacks `python-jose`, `structlog`, and LangGraph; the normal repository conftest/full backend suite was not run locally. The exact commit still requires GitHub Actions verification.

### Remaining production sign-off gates (not closed by this source patch)

1. **Main runtime DB role and checkpoint isolation:** the application still uses the existing privileged database path; `postgres` bypasses RLS. The raw LangGraph checkpointer still shares that privileged URL, and its checkpoint schema has no company key/RLS isolation. TLS is now enforced on that raw connection, but least-privilege runtime and checkpoint isolation are still open.
2. **Queue-claim design:** the active backend's shared ticket queue uses a global claim query. It currently runs under the existing privileged backend connection. A restricted runtime switch requires a narrowly scoped, tested claim mechanism and a complete DB-privilege map first. The optional Space worker is not deployed and remains disabled/out of scope.
3. **Legacy credentials:** the previously verified inventory of 25 non-Fernet records remains unmigrated. Do not run the production migration before the real backup and isolated restore gate.
4. **Stage 7 recovery:** no real PostgreSQL 17 dump, private off-site upload/read-back, or isolated PostgreSQL 17 restore has been proved. No backup host/bucket/runner is configured in the connected Render workspace. Do not provision paid infrastructure or move customer data without an approved recovery destination.
5. **Production operations:** live Render health-check path is blank; external health probe is unverified; `SENTRY_DSN` is absent; effective Render-to-Supabase TLS and trusted proxy-chain behavior are not independently proven from the runtime configuration. The code now forces TLS on the identified direct PostgreSQL paths, but this does not substitute for a live client-side verification.
6. **Supabase advisor warnings:** review the remaining search-path and extension warnings individually; do not apply broad changes without checking dependencies and function definitions.

**Sign-off remains OPEN.** This change closes a concrete code-level TLS gap but does not claim the full production security audit is complete. The earlier completed checks remain closed.

### 2026-12-11 — close remaining TLS bypasses in migration and auxiliary DB paths

- A repository-wide backend connection sweep found additional direct PostgreSQL paths beyond the app runtime: Jarvis restricted-storage bootstrap's privileged admin engine, Alembic's separate `engine_from_config` migration engine, the remote-capable clean-user-data utility, and the legacy Supabase connectivity utility.
- The normal Jarvis restricted-storage connection already uses `_secure_url`; only its bootstrap admin connection needed the shared `database.base._enforce_postgres_sslmode` helper.
- Alembic now normalizes both environment-provided `DATABASE_URL` and its fallback `alembic.ini` URL through the same TLS downgrade prevention before creating its engine.
- The maintenance cleanup engine uses the shared helper; the direct psycopg2 connectivity utility explicitly sets `sslmode=require`.
- Extended `test_all_direct_postgres_connections_enforce_tls` to cover each newly identified path. Local `py_compile` passed for all changed modules and the security test. Focused no-conftest suite remained **50/50 passed** (6 expected Pydantic configuration warnings). Full repository tests were not run locally because the container lacks the complete project's test dependencies; CI is the authoritative full-suite verification.
- Prior commit `3353bf7` passed full GitHub Actions run [#2441](https://github.com/abhaythakur754-0/parwa/actions/runs/48729842116) and its Render deployment is live. This follow-up commit requires its own exact-SHA CI and Render deployment verification.

**Remaining production sign-off is still OPEN:** the privileged main runtime database role and LangGraph checkpoint tenant isolation, global queue claim under a restricted role, real PostgreSQL 17 off-site backup/read-back/isolated restore, the 25 legacy credential migration (blocked by recovery), effective production TLS/proxy verification, Render HTTP health-check configuration/external probe, and production error monitoring remain unverified or operationally blocked. The optional Space worker is not deployed and stays out of the current production scope. No billing, credential values, customer records, DB role, backup destination, or infrastructure resource was changed.

### 2026-12-11 — public repository credential exposure remediation and CI TLS regression fix

- A repository review found hard-coded Supabase PostgreSQL credentials in historical diagnostic scripts under `scripts/`. These values were present in the public Git history and must be treated as compromised. No credential value is repeated in this tracker.
- Removed hard-coded usernames/passwords/hosts from the 13 affected diagnostic scripts. They now obtain the connection URL only from `PARWA_DATABASE_URL` or `DATABASE_URL` using a shared helper; remote PostgreSQL URLs use the central TLS enforcement helper.
- The RLS utility now uses environment-first configuration and a repo-relative local `.env` fallback, with TLS required. The tool-registry direct SQLAlchemy engine now normalizes its URL through the shared TLS guard.
- Added a required security regression test that scans those scripts for credential assignments and credentialed PostgreSQL URL literals.
- The central TLS helper now permits non-TLS only for explicit loopback hosts (`localhost`, `127.0.0.1`, `::1`) to support local PostgreSQL/CI services. Remote PostgreSQL endpoints still have `sslmode=require` enforced unless already using `verify-ca` or `verify-full`. This corrects the PostgreSQL CI service compatibility regression discovered on `b45643f`.
- Local verification: **51 focused tests passed** across production-security configuration, Space-worker role guard, and backup/recovery regressions; `py_compile` passed for the changed app, migration, tests and scripts. Full local backend suite was not run.
- **Credential rotation is NOT complete.** Removing literals from current source does not erase public Git history or invalidate the exposed database password. Rotate the Supabase database password after a real verified backup and isolated restore, update the Render database secret, then verify services reconnect. No live DB password was changed in this pass because recovery has not been proven.
- Commit `3353bf7` passed full CI #2441 and is deployed. Commit `b45643f` exposed a localhost TLS test compatibility regression in PostgreSQL migrations; this follow-up corrects it and requires exact-SHA CI/deployment verification.

**Production security sign-off remains OPEN:** least-privilege main runtime DB role and company-scoped LangGraph checkpoints; a safe tenant-aware global ticket-claim path; verified PostgreSQL 17 backup/off-site read-back/isolated restore; migration of 25 legacy encrypted-credential records only after recovery proof; rotation of historically exposed DB credentials; production monitoring, forwarded-proxy trust, Render HTTP health-check configuration and external health probe. Optional Space worker remains undeployed and excluded from current launch. No billing code/config was changed.

### 2026-12-11 — scrub old work-log connection examples

- The wider repository scan found three historical production Supabase connection examples and several local examples in `worklog.md`. All credential-bearing PostgreSQL URL lines have been replaced with environment-only placeholders.
- The RLS utility's URL parsing now uses `urllib.parse.urlsplit` and percent-decodes only the URL user/password fields; it no longer contains a regex that resembles a credentialed PostgreSQL URI. TLS remains explicitly required on its psycopg2 connection.
- Extended the required credential-regression test to scan `worklog.md` as well as the diagnostic scripts.
- The source scrub does **not** rotate or revoke the database password stored in Git history. Treat the value as compromised and rotate after verified backup and isolated restore.

### 2026-12-11 — final repository sweep: remove production DB URL from test fixture

- The exact source archive was scanned across 2,236 text/source files. This found an additional Jarvis restricted-storage unit-test fixture that copied the production Supabase pooler URL and project reference. Replaced it with a synthetic pooler hostname, synthetic project reference and test-only password; the test continues to exercise session-pooler URL derivation without a production credential.
- Removed the hard-coded local PostgreSQL fallback from destructive `clean_user_data.py`. It now requires an explicit `PARWA_DATABASE_URL` or `DATABASE_URL` and fails closed when neither is set.
- Changed the Alembic ini fallback to a local SQLite database, not a username/password default. Production migrations continue to take their explicit environment URL through the central TLS guard.
- The real database password remains present in prior public Git history and still requires a coordinated rotation after verified backup/restore. Source scrubbing is not credential revocation.

### 2026-12-11 — pin application function search paths

- The live Supabase catalog query identified **105** `public` PL/pgSQL functions owned by the current migration role, all `SECURITY INVOKER` and without an explicit function-level `search_path`; no `SECURITY DEFINER` functions were in this target set.
- Added Alembic revision `056_harden_public_function_search_path` after `055_reconcile_company_id_rls`. It dynamically targets only current-role-owned `public` PL/pgSQL functions with no existing function-level search-path setting, excludes `SECURITY DEFINER`, and sets `search_path` to `pg_catalog, public, pg_temp`. This keeps `pg_temp` last so temporary objects cannot shadow application objects, while existing application objects and pgvector functions in `public` remain resolvable.
- The migration deliberately does not alter extension-owned C functions, `vector` installation location, or any function that already has an explicit search path. Its downgrade is intentionally forward-only so a rollback cannot silently restore mutable function lookup.
- Added a required regression test for the migration filters, fixed path ordering and SQLite no-op behaviour.
- Local verification: `py_compile` passed; Alembic `ScriptDirectory` reports the expected single head `056_harden_public_function_search_path` with parent `055_reconcile_company_id_rls`; focused production-security and Space-worker role tests passed **45/45** with `--noconftest`. The local container does not have flake8 or psycopg2 installed, so lint and the real PostgreSQL migration must be verified by GitHub Actions. A separate legacy Week 8 test module contains five pre-existing path-assumption failures when run from this extracted nested source directory; its other 30 tests passed when that setup class was deselected. That is not recorded as a migration pass.
- This migration has not yet been applied to the live Supabase project at this tracker revision. Verify the exact-SHA CI PostgreSQL migration step, Render deployment, catalog count and Supabase advisor after deployment before closing this item.

**Remaining security sign-off is OPEN:** the main PARWA runtime still connects with the privileged `postgres` role (`BYPASSRLS`); the three active ticket workers use a global queue claim and LangGraph checkpoints remain global/no-company-key; no off-site PostgreSQL 17 backup/read-back/isolated restore exists; the 25 legacy credential rows and public-history-exposed database password remain pending recovery-first migration/rotation; live Render health-check path is blank, no `SENTRY_DSN` is configured, the container trusts all forwarded proxies (`--forwarded-allow-ips='*'`), and an external health probe has not been proven. The optional Space worker is undeployed. The Supabase `vector`-in-public warning remains intentionally untouched pending extension dependency review. No billing code/config, customer data, production role, database password, paid infrastructure, or backup destination was changed.

### 2026-12-11 — PostgreSQL migration CI correction

- The first exact-SHA CI attempt for revision `056_harden_public_function_search_path` failed before applying any function changes. Psycopg treats a literal percent sign in the SQL string passed through `exec_driver_sql` as a parameter placeholder, so the catalog filter's `ILIKE 'search_path=%'` was rejected.
- Replaced the wildcard predicate with `lower(split_part(setting.value, '=', 1)) = 'search_path'`. This preserves the same function-level-config filter without any percent characters in the driver SQL. Updated the migration regression test to pin this exact predicate.
- Local verification after the correction: `py_compile` passed and the production-security plus Space-worker role tests passed **45/45** with `--noconftest`.
- The failed CI run was [#2450](https://github.com/abhaythakur754-0/parwa/actions/runs/48736720868), on `d98ae98`. Render's deploy for that SHA was still queued; Render had not started it, so revision 056 was **not applied to production**. The next commit must pass its exact-SHA PostgreSQL migration test before deployment.

