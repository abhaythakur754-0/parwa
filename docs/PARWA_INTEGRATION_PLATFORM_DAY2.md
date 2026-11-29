# PARWA Integration Platform — Day 2 Security Hardening

**Date:** 2026-11-29  
**Repository:** abhaythakur754-0/parwa  
**Branch:** two only  
**Scope:** Custom REST connector credential storage and outbound URL security. No changes to Agent reasoning, Jarvis, MFA, frontend behavior, provider catalogue, or registry schema.

## 1. Day 2 objectives

| Task | Work | Result |
|---|---|---|
| 2.1 | Reuse a shared outbound URL policy for connector traffic | Implemented |
| 2.2 | Encrypt custom connector credentials on create/update | Implemented |
| 2.3 | Read existing plaintext connector rows and migrate them on first access | Implemented |
| 2.4 | Apply SSRF protection to connector connection tests | Implemented |
| 2.5 | Apply SSRF protection to live custom connector actions | Implemented |
| 2.6 | Apply SSRF protection to OpenAPI URL import | Implemented |
| 2.7 | Add focused security regression tests | Added; CI result tracked by commit |
| 2.8 | Validate against Graphify impact map and full CI | Pre-change Graphify passed; post-change result pending |

## 2. Implementation decisions

- Reuse backend/app/security/outbound_url.py, the existing webhook URL validator and DNS-pinned HTTPS client. No second SSRF module is introduced.
- DNS answers are checked immediately before connection. The HTTPS socket connects to a checked IP while TLS SNI and certificate validation use the original hostname.
- Custom connector and OpenAPI HTTP requests use HTTPS on port 443 only, do not follow redirects, ignore ambient proxy settings, and cap response bodies.
- The webhook post_public_https_url interface remains compatible with its existing caller.
- New and updated auth configs are encrypted through the existing shared token-encryption helper. Both existing credential columns store ciphertext.
- Legacy plaintext JSON values are detected only when the value is not a Fernet token. On first trusted read, the value is re-encrypted into both columns. Unreadable ciphertext fails closed.
- Runtime action paths cannot set a new scheme or authority, include a query or fragment, contain backslashes, or escape the connector base path with parent-directory segments, including encoded parent segments. Path parameters are URL-encoded.
- A connector's test endpoint must resolve to the same public HTTPS host and port as its configured base URL. Auth headers are never sent to a different test host or to URLs with query strings.
- Linked Integration lookups in both the management service and runtime also require the connector's company_id, preventing a cross-tenant relationship from migrating or loading another tenant's credential row.
- Both custom-connector and general integration API config responses recursively mask secret-like fields, including access keys and nested Authorization/private-key values.
- Runtime errors log action/status/type only; upstream response bodies are not written to logs.

## 3. Files changed

- backend/app/security/outbound_url.py
- backend/app/security/custom_connector_credentials.py (new)
- backend/app/services/custom_connector_service.py
- backend/app/services/integration_service.py
- backend/app/core/react_tools/custom_connector_client.py
- backend/app/services/openapi_importer_service.py
- backend/tests/unit/test_custom_connector_security.py (new)

## 4. Security behavior

| Entry point | Required behavior |
|---|---|
| Create/update custom connector | Reject non-HTTPS, private/local/metadata destinations and non-443 ports |
| Test connector | Pinned public HTTPS GET to the connector's own host only; no redirects; bounded response |
| Execute custom action | Tenant-matched connector lookup, safe host-preserving path join, pinned public HTTPS, no redirects, bounded response |
| Import OpenAPI by URL | Pinned public HTTPS GET, no redirects, query strings rejected, 2 MiB response cap |
| Store auth config | Fernet encryption at rest in both existing credential columns |
| Read legacy auth config | One-time lazy migration to ciphertext; invalid ciphertext blocks execution |
| Return auth config | Recursively mask secret-like fields in both integration APIs |

## 5. Verification and rollout limits

- The pre-change Graphify workflow completed successfully on branch two; its artifact and depth-3 impact report were reviewed before application edits.
- Post-change Graphify and the existing repository CI workflows are triggered for the current branch state. Their final status must be recorded after completion.
- The final branch comparison shows seven Day 2 files changed from the Day 1 baseline. The default main branch was not modified.
- No production database rows are bulk-migrated by this code change alone. Each legacy connector migrates when first read by service/runtime logic. Backups and encryption-key availability must be confirmed before rollout.
- No live provider credential, CRM Analyser, Superglue call, or customer data was used for these checks.
- Port 443 is intentionally the supported outbound port for custom connectors in this phase. Supporting additional ports requires an explicit allowlist decision and regression tests.

**Day 2 sign-off:** pending successful post-change Graphify and CI runs. Production rollout remains a separate controlled action.
