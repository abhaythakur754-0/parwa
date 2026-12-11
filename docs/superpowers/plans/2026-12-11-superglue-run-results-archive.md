# Superglue Run-Results Archive Integration Plan

> **For agentic workers:** Execute inline on the existing authorized branch `two`. Do not create branches, worktrees, or parallel agents.

**Goal:** Use the existing Superglue OSS run-results archive to provide trustworthy evidence for PARWA's custom-provider verification without weakening tenant isolation or fail-closed behavior.

**Architecture:** Extend the existing `verify_custom_provider_via_superglue` flow in `backend/app/core/superglue_client.py`. The provider request remains a read-only temporary Superglue tool. Supply the archive ingest webhook URL when starting the run, then retrieve the evidence bundle from the `/sgq` archive using its dedicated bearer credential. Validate run identity, temporary tool identity, execution status, and HTTP evidence before returning success. Do not add a second integration registry or change CRM Analyser.

**Tech Stack:** Existing Python/httpx client, pytest tests, GitHub Actions integration workflow.

**Spec:** User-provided 2026-12-11 Vibe Coder report describing the `sg-queue` v3 archive, `POST /sgq/run-results/ingest?token=...`, `GET /sgq/run-results/<RUN_ID>`, success evidence `httpStatusClass=2xx` with source `step-success-implies-2xx`, and exact HTTP status on failed requests.

## Global Constraints

- Work only on branch `two`; do not modify or push `main`.
- Preserve existing Superglue temporary-tool creation, read-only GET, and cleanup behavior.
- Never mark a provider verified from run status alone.
- Keep exact numeric HTTP status distinct from inferred HTTP status class.
- Do not log or expose provider credentials, archive tokens, or webhook query tokens.
- Use synthetic test fixtures only; no customer data, writes, payments, live messages, Builder Agent, or separate LLM key.
- Do not rerun previously passed CI/browser suites unless a changed path or failure requires it; run only new focused verification plus the dedicated live integration check.
- Treat archive authorization, identity binding, and persistence as security boundaries. Missing or inconsistent evidence must fail closed.

## Review Focus

- Missing archive credentials or archive service unavailable must leave provider unverified.
- Unauthorized or malformed archive responses must leave provider unverified and must not leak tokens.
- Run ID or temporary tool ID mismatch must be rejected.
- Explicit HTTP 404 must be rejected; inferred 2xx may be accepted only with the exact documented source and successful run/step state.
- Temporary tool cleanup failure must continue to override an otherwise successful verification.

---


## Execution result — 2026-12-11

- Implementation commit: `dcb1e5a196b301ff2adfaf33e8ed646066a58042`; current branch head after test-fixture and workflow follow-ups: `0ae88b4b7f566834c8fbf4f4a374a22774b0ae78`.
- CI run `48776418110`: PASS on the exact current head, including 618 backend unit tests, 114 security tests, 34 mocked Superglue client contract tests, 18 action-safety tests, 3 disconnect-cleanup tests, frontend checks, and verified source packaging.
- Archive-only live workflow run `48774295281`: BLOCKED at preflight because GitHub Actions secrets `SUPERGLUE_ARCHIVE_INGEST_TOKEN` and `SUPERGLUE_ARCHIVE_READ_TOKEN` were empty. No Superglue run was made.
- Remaining live acceptance: configure those two secret values in GitHub Actions and the backend runtime, then run the archive-only synthetic provider lifecycle once. Do not rerun the previously passed CRM Analyser, Superglue catalogue, or tenant namespace smoke checks.
- Production-ready sign-off remains blocked until the live archive-backed provider verification passes.

### Task 1: Extend Superglue archive evidence retrieval

**Files:**
- Modify: `backend/app/core/superglue_client.py`
- Test: `backend/app/tests/test_superglue_client.py`

**Interfaces:**
- Preserve `verify_custom_provider_via_superglue(system_id, tenant_id, test_url, auth_type, credentials)`.
- Add private helpers only if needed for archive URL derivation, safe evidence parsing, and bounded polling.
- Continue returning `success`, `status_code`, `result_storage_available`, and a safe human-readable message; add explicit evidence-source/status-class fields only if the caller needs them.

- [x] Add focused tests for archive success evidence, exact failure status, unauthorized/missing archive, malformed response, run/tool mismatch, and cleanup failure.
- [x] Updated stale provider-verification unit fixtures to the archive contract; CI confirmed the final focused and regression suites pass.
- [ ] A separate pre-implementation red-phase run of the new archive-specific tests was not performed because local checkout execution was unavailable.
- [x] Add webhookUrl to the Superglue run request and retrieve the archive record by the returned run ID.
- [x] Validate run identity and temporary tool identity before trusting evidence.
- [x] Accept inferred 2xx only when run and provider step both succeeded and evidence source is exactly `step-success-implies-2xx`; keep numeric `status_code=None`.
- [x] Keep all failure paths fail-closed and redact sensitive values.

### Task 2: Wire secure configuration into the live integration workflow

**Files:**
- Modify: `.github/workflows/integration-sandbox.yml`
- Modify: `backend/app/tests/test_superglue_client.py` (configuration coverage)

- [x] Add the archive endpoint and its separate retrieval/ingest credentials as masked environment variables from GitHub Secrets.
- [x] Make preflight identify missing archive configuration by secret name only; never print values.
- [x] Keep the existing CRM Analyser and Superglue phases; add no Builder Agent or unrelated tests; add an archive-only mode to avoid repeating those completed phases.
- [x] Confirm workflow still runs only on branch `two`.
- [ ] Run the archive-only live provider lifecycle once both archive credentials are available; do not repeat the completed CRM Analyser, Superglue catalogue, or tenant namespace checks.

### Task 3: Correct project status and record evidence

**Files:**
- Modify: `STATE.md`
- Modify: `worklog.md`
- Optionally modify: `PARWA_Architecture_Design_Document.md` only if the archive changes an approved responsibility boundary.

- [x] Replace stale instructions to enable a nonexistent Store run results setting with the actual OSS archive path.
- [x] Record exact new focused test and live workflow outcomes, with run IDs and remaining blockers.
- [x] Review the final diff for scope, security, secret leakage, and consistency.
- [ ] Do not declare the integration phase production-ready unless live archive-backed provider verification and the existing integration acceptance criteria are evidenced.


## Superseded — 2026-12-11

The archive-token approach was removed after the user clarified that their Superglue setup consists of the API URL and API key only. Do not reintroduce separate archive credentials as a required dependency. Use Superglue's native run/results API and the current status/worklog.
