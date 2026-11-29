# PARWA Integration Platform — Day 3 Lifecycle Hardening

**Date:** 2026-11-29  
**Repository:** `abhaythakur754-0/parwa`  
**Branch:** `two` only  
**Scope:** Truthful connection disconnect lifecycle and credential-use shutdown. No Agent/Jarvis behavior, frontend redesign, new registry, or provider customer-data sync.

## 1. Day 3 objectives

| Task | Work | Result |
|---|---|---|
| 3.1 | Define durable `disconnect_pending` and `revocation_failed` states using the existing status column | Implemented |
| 3.2 | Stop credential lookup as soon as disconnect begins | Enforced by the existing active/verified credential filter plus the new transition |
| 3.3 | Prevent re-testing a failed/disconnected connection from silently reactivating it | Implemented |
| 3.4 | Reuse the existing tenant-scoped Superglue revoke operation and only remove local rows after revoke + local cleanup succeed | Implemented |
| 3.5 | Stop generic DELETE from bypassing disconnect/revocation | Implemented |
| 3.6 | Report direct-provider connections without a revoke adapter as `revocation_failed`, not disconnected | Implemented; intentional boundary |
| 3.7 | Add deterministic lifecycle regression tests and trace affected source paths | Implemented |

## 2. Lifecycle rules

- `active` / `verified` are the only states that qualify for internal credential lookup.
- A disconnect request first persists `disconnect_pending`, immediately preventing new credential lookups.
- Failed local cleanup or remote revoke persists `revocation_failed`; encrypted credentials remain stored for a controlled retry but cannot be retrieved by normal active-integration lookup.
- `disconnected` can be set only from `disconnect_pending`, after the caller has confirmed remote revoke and local cleanup. POST disconnect keeps this durable state; DELETE can then remove the empty row.
- Credential ciphertext is cleared on the verified `disconnected` transition.
- Hard deletion is rejected unless the row is already `disconnected` and its credential field is empty.
- Superglue-managed connections reuse the tenant-scoped remote revoke operation. POST disconnect retains a credential-free `disconnected` row; DELETE removes it only after verified revocation and related-row cleanup.
- Direct catalogue integrations do not yet have a provider-neutral revoke contract. PARWA disables local execution and returns `REMOTE_REVOCATION_UNSUPPORTED`; it does not claim remote revocation or allow hard deletion.

## 3. Important implementation boundary

This day does not invent generic OAuth revocation URLs or assume that deleting a local API key revokes the provider's credential. Provider-specific revoke adapters for direct integrations remain a later task. The safe behavior today is to stop local use and retain a retry/reconciliation record until the provider credential is actually revoked.

## 4. Changed files

- `backend/app/services/integration_service.py`
- `backend/app/api/integrations.py`
- `backend/app/api/superglue_systems.py`
- `backend/tests/unit/test_integration_disconnect_lifecycle.py` (new)

## 5. Verification

- Focused local unit tests are run only for quick diagnosis.
- Full backend/frontend/Playwright checks remain GitHub Actions authority.
- Direct source review traces disconnect callers, local cleanup, remote revoke handling and DB credential-use filters; full GitHub Actions checks are the verification authority.
- No real provider key, CRM Analyser request, customer data, or live mutating provider operation is used in CI.

**Day 3 sign-off:** lifecycle semantics and regression tests completed on branch two. GitHub Actions run 46212690988 passed backend, frontend and Playwright checks on the Day 3 implementation commit. Direct-provider revocation without a provider-specific adapter remains intentionally marked `revocation_failed`.
