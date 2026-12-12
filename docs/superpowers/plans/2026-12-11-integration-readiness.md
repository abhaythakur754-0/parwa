# PARWA Integration Readiness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make supported PARWA integrations evidence-based, CRM Analyser-first, and tenant-safe while documenting external runtime blockers honestly.

**Architecture:** Preserve the current CRM Analyser → PARWA requirement checklist → native/Superglue integration architecture. Use the existing Superglue run-results endpoint for provider evidence, existing CRM verification metadata for UI gating, and the existing JSON requirement payload to persist tenant-owned knowledge document links without adding a second registry or database migration.

**Tech Stack:** FastAPI, SQLAlchemy, Pydantic, React/TypeScript, Playwright, GitHub Actions, Superglue OSS, CRM Analyser.

**Spec:** `docs/superpowers/specs/2026-12-11-integration-readiness-design.md`

## Global Constraints

- Work only on branch `two`; never modify or push `main`.
- Never create additional branches, Git worktrees, or parallel agents.
- Preserve existing architecture, instruction files, and skills.
- Use existing Superglue and CRM Analyser credentials/credits; no separate LLM API key or Builder Agent credit.
- Use synthetic sandbox data only; no customer records, payments, or live messages.
- A successful Superglue orchestration run is not provider verification without provider HTTP evidence.
- Schema discovery does not prove write permission or freshness.
- Database connectors remain read-only.
- OAuth-only providers remain disabled when the deployed Superglue OSS runtime lacks managed OAuth support.

## Review Focus

1. Run ID exists but `resultStorageUri` is absent while the results endpoint is available — the verifier must still retrieve and parse the HTTP evidence.
2. Superglue returns 404/no stored results or malformed step data — verification must remain false and provide actionable runtime guidance.
3. A customer submits a document ID from another tenant, a failed document, or a document with no parsed chunks — the API must reject it without exposing the document.
4. A CRM row is `active` or `connected` but `is_verified` is false — CRM Analyser and the wider catalogue must remain gated.
5. CRM Analyser errors or returns no recommendations — the full catalogue must become available as a fallback after the request settles.
6. Supported helpdesk sources (Zendesk, Freshdesk, Intercom) appear in CRM-first onboarding; a verified Intercom connection unlocks analysis.

---

### Task 1: Superglue provider evidence

**Files:**
- Modify: `backend/app/core/superglue_client.py`
- Test: `backend/app/tests/test_superglue_client.py`
- Test: `backend/tests/unit/test_superglue_provider_healthchecks.py`

**Interfaces:**
- Consumes: existing `verify_custom_provider_via_superglue(...)` contract and Superglue `runId`/step-result payloads.
- Produces: the same verification result shape, with an additional results lookup when a run ID exists and no HTTP evidence is present.

- [x] Add a regression test for a successful results lookup when the run response omits `resultStorageUri`.
- [x] Add a regression test proving missing results still fail closed.
- [x] Attempt `GET /v1/runs/{runId}/results` whenever a run ID exists and HTTP evidence is absent.
- [x] Return actionable guidance for the Superglue 404/no-results condition.
- [x] Run Superglue client contract tests, backend unit/security suites, and the full relevant CI backend checks; all passed in CI run `48759647241`.

### Task 2: CRM verification and catalogue sequencing

**Files:**
- Modify: `src/app/dashboard/integrations/page.tsx`
- Modify: `src/components/integrations/CRMAnalyzerCard.tsx`
- Modify: `src/components/onboarding/IntegrationStep.tsx`
- Test: `tests/e2e/integrations-dashboard.spec.ts`

**Interfaces:**
- Consumes: `IntegrationResponse.is_verified`, Superglue `local_verified` metadata, and CRM Analyser's completed/error response.
- Produces: a strict verified-CRM gate and an `onAnalysisSettled` callback from `CRMAnalyzerCard`.

- [x] Gate CRM Analyser visibility on `is_verified === true`, not status labels alone.
- [x] Keep the wider catalogue hidden while the first CRM Analyser request is pending.
- [x] Reveal the catalogue after analysis success or error so Superglue remains a fallback.
- [x] Show unverified Superglue providers as requiring verification rather than verified.
- [x] Add browser coverage for active-but-unverified CRM and delayed Analyzer completion.
- [x] Add browser coverage for CRM Analyser failure fallback and native helpdesk/Intercom onboarding.
- [x] Run browser E2E and frontend lint/type-check/build; all passed in CI run `48759647241` and Browser Backend E2E run `48759647281`.

### Task 3: Knowledge document traceability

**Files:**
- Modify: `backend/app/services/integration_requirements.py`
- Modify: `backend/app/api/integrations.py`
- Modify: `src/components/integrations/IntegrationRequirementsChecklist.tsx`
- Test: `backend/tests/unit/test_integration_requirements.py`
- Test: `tests/e2e/integrations-dashboard.spec.ts`

**Interfaces:**
- Consumes: persisted `CRMAnalysisResult.integration_requirements`, tenant-scoped `KnowledgeDocument` rows, and checklist PATCH payloads.
- Produces: `available_documents`, `linked_document_ids`, and `linked_documents` on the existing requirements API response.

- [x] Preserve PARWA-owned document links only when normalizing persisted requirements; drop links supplied by external CRM Analyser output.
- [x] Prevent provider connection or schema discovery from satisfying knowledge/policy requirements.
- [x] Validate document ownership, completion status, and parsed chunk count before saving links.
- [x] Render document checkboxes for knowledge/policy requirements and label links as unverified.
- [x] Add unit coverage for untrusted external document IDs and provider/document links not auto-satisfying a knowledge gap.
- [x] Add browser coverage for linking a completed document.
- [x] Run backend and browser suites; tenant document-link API checks, browser linking flow, and Superglue OSS tenant namespace probe passed. The OSS probe does not prove Enterprise service-account isolation.

### Task 4: Production-readiness verification and handoff

**Files:**
- Update: `STATE.md`
- Update: `worklog.md`
- Review: all files changed since base commit `b16d20509ad061dc01e75def2502d03fa7b6cd41`

- [x] Run backend unit/security tests, frontend lint/type-check/build/tests, Playwright browser E2E, Rust build, and SQLite/PostgreSQL migration checks; all passed in CI run `48759647241` and browser run `48759647281`.
- [x] Run the live CRM Analyser and Superglue sandbox workflow; all service/contract checks passed, while PARWA provider verification remained blocked by missing HTTP evidence (run `48758352536`).
- [ ] Confirm provider verification with a fresh Superglue run after result storage is enabled or the runtime is upgraded.
- [x] Perform a whole-branch self-review; no subagent reviewer was used because the repository prohibits parallel agents.
- [x] Update `STATE.md` and append a dated worklog entry with exact pass/fail/blocked evidence.
- [x] Report remaining OAuth, write-permission, and freshness constraints without claiming unsupported capabilities.

## Execution Notes

- Execution method: inline implementation in this session, as requested by the user.
- Ruling: no isolated Git worktree or parallel agents; repository instructions explicitly prohibit both. Work remains on branch `two`.
- Ruling: no provider-specific OAuth implementation without a compatible runtime and provider application credentials; the current OSS runtime rejects managed OAuth.
- Ruling: document links are user-selected references, not automatic satisfaction evidence; this avoids claiming policy coverage from filenames or provider connectivity.
- Ruling: provider verification remains fail-closed until Superglue exposes an HTTP response status; a 404 from the results endpoint is an external runtime/configuration blocker.
