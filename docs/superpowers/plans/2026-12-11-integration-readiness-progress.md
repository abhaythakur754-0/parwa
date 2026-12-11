# SDD ledger — plan: docs/superpowers/plans/2026-12-11-integration-readiness.md

**Workspace ruling:** The repository explicitly forbids Git worktrees and parallel agents. This ledger is committed under the plan directory instead of an ignored worktree workspace. All edits remain on branch `two`.

**Base:** `b16d20509ad061dc01e75def2502d03fa7b6cd41`  
**Verified implementation head:** `6c2766f9d6ccaec51e724864f435406358325ff9`

## Task 1: Superglue provider evidence

- Added tests for results lookup without `resultStorageUri` and fail-closed behavior when the results endpoint returns 404.
- Fixed the guard so a run ID is sufficient to attempt the results endpoint when HTTP evidence is absent.
- Added actionable guidance for enabling **Store run results** or upgrading the runtime.
- Updated the existing provider-healthcheck test to expect the results lookup.
- Verification: CI run `48756476235` passed the Superglue client contract suite, including the new empty-`http`-object fallback and result-storage diagnostic. Test-first run `48755756163` reproduced the edge case before the fix.
- External evidence: live run `48756476413` passed Superglue system/tool/auth and tenant-isolation checks, but provider verification remains BLOCKED because the deployed runtime still returned no provider HTTP status or stored run-result evidence. The earlier run `48750197892` had the same external limitation.

## Task 2: CRM verification and catalogue sequencing

- Dashboard now requires `is_verified === true` for CRM unlock.
- The wider catalogue stays hidden until CRM Analyser settles; the catalogue is revealed after success or error.
- Superglue catalogue status no longer labels an unverified `active` connection as verified.
- Added Playwright cases for an active-but-unverified CRM and delayed CRM Analyser completion.
- Verification: Browser Backend E2E run `48756476281` PASS; the CRM-first gate, delayed analysis sequencing, and connect/verify/reload/disconnect path passed.

## Task 3: Knowledge document traceability

- Knowledge/policy requirements cannot be satisfied by a connected provider or database schema alone.
- Customers can link completed tenant-owned knowledge documents; the API validates tenant ownership, completed status, and non-empty parsed chunks.
- Links remain explicitly unverified and do not auto-satisfy requirements.
- External CRM Analyser output cannot inject PARWA-owned document links; persisted requirement records are the only trusted source for those links.
- Added backend API coverage for cross-tenant, processing, empty-chunk, and valid document-link cases, plus browser E2E coverage.
- Verification: CI run `48756476235` backend unit suite PASS; Browser Backend E2E run `48756476281` PASS.

## Task 4: Production-readiness verification

- CI run `48756476235`: backend and frontend test jobs PASS, including SQLite/PostgreSQL migrations, Rust build, flake8, backend unit/security suites, Superglue contracts, action-safety API tests, disconnect cleanup, Redis image smoke, frontend lint/type-check/build/unit tests, and browser smoke. Verified source-snapshot packaging was in progress at the last check.
- Browser Backend E2E run `48756476281`: PASS.
- Live integration run `48756476413`: CRM Analyser contract, Superglue auth/system/tool checks, tenant isolation, and isolated service checks PASS; provider lifecycle BLOCKED by missing HTTP/result evidence.
- User/admin action: enable Superglue **Store run results** in Settings → Organization if available, or upgrade the runtime to return full step HTTP metadata. Rerun live provider verification afterward.
- OAuth-only providers remain unsupported by the deployed OSS runtime. Write permissions and data freshness remain unverified until provider-specific evidence exists.

**Current conclusion:** core integration code and automated CI/browser verification are green; the integration phase is not fully production-ready until live provider verification succeeds and remaining provider-specific capability gaps are resolved or explicitly scoped out.

## Rulings

1. Use the Superglue results endpoint even when `resultStorageUri` is omitted — the runtime may expose results by run ID; if it does not, verification remains blocked.
2. Do not treat `run.status == success` as provider authentication evidence — it can represent orchestration success without a provider HTTP response.
3. Do not auto-satisfy knowledge requirements from filenames or provider connectivity — linked documents are references, not proof of content.
4. Keep database access read-only and leave write/freshness requirements open without provider-specific evidence — expanding permissions without proof would create an unsafe capability claim.
5. Keep OAuth disabled on the current runtime — it rejects managed OAuth endpoints; enabling the UI without runtime support would create a broken connection flow.
6. Use a self-review rather than a subagent reviewer — no subagent tool is available and the repository prohibits parallel agents. This is weaker than an independent review.


## Final verification continuation — 2026-12-11

- CRM-first onboarding now includes the supported native helpdesk providers. Intercom is recognized as a verified support source. Test-first run `48759103219` reproduced both gaps (6 passed, 2 failed); post-fix browser run `48759647281` passed all 8 tests.
- Added a CRM Analyser-error fallback browser case. It passed in run `48759647281`.
- Optimized `.github/workflows/integration-sandbox.yml` path filters so dashboard-only/E2E-only changes do not invoke live Superglue/CRM Analyser checks. Backend integration/API changes still trigger live checks.
- CI run `48759647241` passed backend/frontend checks, migrations, Rust build, security regressions, Superglue client contracts, action safety, disconnect cleanup, Redis smoke, and source packaging.
- Live integration run `48758352536` passed credential preflight/config push, Superglue system/tool/auth smoke, OSS namespace resolution, CRM Analyser phase 0/2 and isolated service checks. Provider lifecycle remained blocked because Superglue omitted HTTP response evidence and did not provide stored run results.
- CRM Analyser synthetic contract: 7 tickets; 5 integration recommendations; 4 structured data requirements; 3 database requirements; 10 knowledge/policy gaps.
- Superglue OSS namespace isolation is limited to tenant-prefixed Systems/Tools and PARWA authorization; Enterprise service accounts are unavailable on the current runtime.
- A verified source archive for `6c2766f9d6ccaec51e724864f435406358325ff9` was downloaded and ZIP integrity verified.
- Remaining external dependency: organization admin enables **Store run results** under Settings → Runs or Settings → Organization, depending on deployed version. If unavailable, runtime upgrade/configuration is required. Only future runs are stored.
- OAuth-only provider support, write-permission proof, and data-freshness proof remain explicitly out of scope/unverified; do not claim production readiness for those capabilities.
