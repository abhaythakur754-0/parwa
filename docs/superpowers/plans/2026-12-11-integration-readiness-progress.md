# SDD ledger — plan: docs/superpowers/plans/2026-12-11-integration-readiness.md

**Workspace ruling:** The repository explicitly forbids Git worktrees and parallel agents. This ledger is committed under the plan directory instead of an ignored worktree workspace. All edits remain on branch `two`.

**Base:** `b16d20509ad061dc01e75def2502d03fa7b6cd41`  
**Current implementation head at ledger creation:** `1e33970e95121e5d0e8bede26fc41d11449204f1`

## Task 1: Superglue provider evidence

- Added tests for results lookup without `resultStorageUri` and fail-closed behavior when the results endpoint returns 404.
- Fixed the guard so a run ID is sufficient to attempt the results endpoint when HTTP evidence is absent.
- Added actionable guidance for enabling **Store run results** or upgrading the runtime.
- Updated the existing provider-healthcheck test to expect the results lookup.
- Verification: pending final CI run on current branch head.
- External evidence: live run `48750197892` reported Superglue system/tool/auth smoke PASS, tenant-isolation PASS, CRM Analyser contract PASS, and provider verification BLOCKED because `GET /v1/runs/{runId}/results` returned 404 and no HTTP status was available.

## Task 2: CRM verification and catalogue sequencing

- Dashboard now requires `is_verified === true` for CRM unlock.
- The wider catalogue stays hidden until CRM Analyser settles; the catalogue is revealed after success or error.
- Superglue catalogue status no longer labels an unverified `active` connection as verified.
- Added Playwright cases for an active-but-unverified CRM and delayed CRM Analyser completion.
- Verification: pending final browser E2E run.

## Task 3: Knowledge document traceability

- Knowledge/policy requirements cannot be satisfied by a connected provider or database schema alone.
- Customers can link completed tenant-owned knowledge documents; the API validates tenant ownership, completed status, and non-empty parsed chunks.
- Links remain explicitly unverified and do not auto-satisfy requirements.
- External CRM Analyser output cannot inject PARWA-owned document links; persisted requirement records are the only trusted source for those links.
- Added backend unit and browser E2E coverage.
- Verification: pending final backend and browser runs.

## Task 4: Production-readiness verification

- Pending final backend/frontend/browser CI results and documentation update.
- Superglue result-storage setting/runtime remains an external blocker. A fresh live provider verification is required after it is enabled/upgraded.
- OAuth-only providers remain unsupported by the deployed OSS runtime. Write permissions and data freshness remain unverified until provider-specific evidence exists.

## Rulings

1. Use the Superglue results endpoint even when `resultStorageUri` is omitted — the runtime may expose results by run ID; if it does not, verification remains blocked.
2. Do not treat `run.status == success` as provider authentication evidence — it can represent orchestration success without a provider HTTP response.
3. Do not auto-satisfy knowledge requirements from filenames or provider connectivity — linked documents are references, not proof of content.
4. Keep database access read-only and leave write/freshness requirements open without provider-specific evidence — expanding permissions without proof would create an unsafe capability claim.
5. Keep OAuth disabled on the current runtime — it rejects managed OAuth endpoints; enabling the UI without runtime support would create a broken connection flow.
6. Use a self-review rather than a subagent reviewer — no subagent tool is available and the repository prohibits parallel agents. This is weaker than an independent review.
