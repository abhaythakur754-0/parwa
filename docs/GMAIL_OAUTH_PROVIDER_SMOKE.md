# Gmail OAuth provider smoke test

This is an **opt-in live-provider check**. It runs only when the
`verify_gmail_read` input is enabled in the External Integration Sandbox
workflow on branch `two`.

## What it verifies

1. The dedicated test tenant's Superglue service-account key decrypts through
   PARWA's normal tenant credential lookup.
2. Superglue reports an authorized Gmail connection for that tenant.
3. The configured Superglue tool is tenant-namespaced, active, and contains
   only HTTPS GET request steps targeting `gmail.googleapis.com` with
   `systemId: "gmail"` (transform steps are allowed).
4. PARWA executes the tool through `superglue_client.execute_tool()`.
5. The durable Superglue call queue has no unresolved record after success.

The test does not send, reply to, delete, label, or modify messages. It does
not print message content or credential values. Use a dedicated Gmail test
mailbox containing non-customer test data.

## Required GitHub Actions secrets

Configure these repository secrets before enabling the workflow input:

- `SUPERGLUE_API_URL`: Superglue core API base URL.
- `SUPERGLUE_AUTH_TOKEN`: Superglue administrative API token.
- `SUPERGLUE_TEST_TENANT_ID`: the PARWA company UUID associated with the
  dedicated Superglue tenant account.
- `SUPERGLUE_TEST_TENANT_API_KEY`: that tenant's Superglue service-account
  key. It must belong to the same tenant ID above.
- `SUPERGLUE_GMAIL_READ_TOOL_ID`: the raw (not already namespaced) ID of a
  pre-created, tenant-owned Gmail read tool.

The tool must have no required input fields and must contain only the exact
Gmail profile GET above. Do not add transforms, extra steps, query parameters,
or a manually supplied Authorization header. Use a dedicated test mailbox,
not a live customer mailbox. The profile endpoint returns mailbox profile
metadata only; the smoke does not retrieve message IDs or message contents.
Use the least-privilege supported Gmail profile scope configured in the
dedicated OAuth test app.

The workflow creates a temporary SQLite database and encrypts the tenant key
there using a test-only key. It does not modify production PARWA data. The
real Gmail OAuth grant and tool remain in the dedicated Superglue test tenant.
