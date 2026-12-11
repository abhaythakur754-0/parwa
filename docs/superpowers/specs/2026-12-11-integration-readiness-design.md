# PARWA Integration Readiness Design

**Date:** 2026-12-11  
**Status:** Implementation and automated verification complete on branch `two`; live provider verification remains blocked by Superglue result evidence

## Intent

Make the existing PARWA integration flow honest and operationally safe: a provider is verified only when PARWA has evidence that the provider accepted the configured credentials; customers see the wider integration catalogue only after a verified CRM has completed CRM Analyser; and CRM Analyser knowledge/policy gaps can be associated with tenant-owned knowledge documents without treating a link as proof that the content satisfies the requirement.

The user explicitly asked to continue implementation inline and complete the integration phase. This document records the engineering decisions for that work.

## Goals

- Retrieve Superglue run-result evidence when a run ID exists, even when the run response omits `resultStorageUri`.
- Keep provider verification fail-closed when Superglue does not return an HTTP response status.
- Give administrators a clear action when the deployed Superglue runtime does not retain run results.
- Require PARWA verification evidence, not a generic `active` or `connected` label, before treating a CRM or helpdesk source as connected.
- Include supported helpdesk providers in CRM-first onboarding and recognize verified Intercom as a support source.
- Hold the wider integration catalogue until the verified CRM's CRM Analyser request has settled; expose the catalogue after success or error so users retain a fallback.
- Let customers link completed, tenant-owned knowledge documents to knowledge/policy requirements.
- Never allow external CRM Analyser output to inject PARWA-owned document links or mark linked document contents as verified.

## Non-goals

- Do not implement provider-specific OAuth clients in this phase. The deployed Superglue OSS runtime currently rejects managed OAuth and does not expose the required managed OAuth endpoints.
- Do not infer write permissions from schema discovery or a successful read request.
- Do not infer data freshness from a connection test; provider-specific data retrieval/sync evidence is still required.
- Do not make database connectors writable; existing database access remains read-only.
- Do not introduce another agent, integration registry, or parallel integration framework.
- Do not change ticket-solving/Jarvis agents, MFA, `main`, or unrelated product areas.

## Approaches Considered

### Superglue verification

1. **Trust run-level success.** Rejected: a successful Superglue orchestration run does not prove that the provider accepted credentials.
2. **Bypass Superglue and call each provider directly from PARWA.** Rejected: duplicates provider-specific auth behavior and bypasses the integration runtime.
3. **Use the Superglue run-results endpoint whenever a run ID exists, and retain fail-closed behavior if evidence is still absent.** Chosen: smallest change consistent with the existing architecture and security contract.

### CRM catalogue timing

1. **Show the full catalogue immediately after CRM connection.** Rejected: contradicts the requested CRM Analyser-first onboarding flow.
2. **Hide the wider catalogue until CRM Analyser returns or errors, then show it as fallback.** Chosen: recommendations are not shown prematurely, while an Analyzer outage does not strand the customer.

### Knowledge requirements

1. **Automatically mark a requirement satisfied from document filename or provider connection.** Rejected: neither proves document content or policy coverage.
2. **Allow the customer to link completed tenant-owned documents, show the link as unverified, and keep the requirement open until separately confirmed.** Chosen: traceable and tenant-scoped without overstating evidence.

## Architecture and Constraints

- Continue using the existing `Integration`, `DBConnection`, and `CRMAnalysisResult.integration_requirements` structures.
- Persist document links inside the existing JSON requirement records; no database migration is needed.
- API reads and writes must scope documents by `user.company_id`, require `status == completed`, and require non-empty parsed chunks.
- External CRM Analyser data is normalized through an allowlist; only PARWA's persisted requirement records may retain document links.
- Keep all work on branch `two`; never modify or push `main`; do not create branches or Git worktrees; do not use parallel agents.
- Use existing Superglue and CRM Analyser credentials/credits. No separate LLM API key or Builder Agent credit is required.
- Use synthetic test data only; do not send customer records, payments, or live messages during sandbox verification.

## Acceptance Criteria

- A run with a run ID and no storage URI still attempts `GET /v1/runs/{runId}/results`.
- If results are absent or HTTP status is missing, provider verification remains false and the API returns actionable Superglue runtime guidance.
- An `active` CRM record with `is_verified == false` does not unlock CRM Analyser or the full catalogue.
- The full catalogue remains hidden while the first CRM Analyser request is pending and becomes available after success or error.
- Knowledge document links are tenant-validated and displayed as unverified; a provider connection or document link alone cannot satisfy a knowledge requirement.
- Backend, frontend, browser E2E, migrations, tenant-isolation, CRM Analyser contract, and Superglue sandbox checks are run and their actual results recorded.
- Production readiness is not claimed while live provider verification remains blocked by missing Superglue execution evidence.

## External Dependencies

The deployed Superglue runtime currently returns no stored run-result evidence and omits HTTP response metadata. Organization admins should look for **Store run results** under Settings → Runs or Settings → Organization, depending on deployed version. It is off by default and applies only to runs started after enabling. If the option is absent on the OSS runtime, upgrade/configure the runtime to expose stored run results or step HTTP metadata.
