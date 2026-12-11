# PARWA Stage 7 — Backup and Recovery Safety

**Status: PARTIAL — the scheduled Supabase CLI/R2 workflow is prepared and locally checked; a real off-site backup and isolated restore remain required.**

## Production configuration

Use the repository workflow `.github/workflows/supabase-production-backup.yml` for the managed Supabase project. It runs daily at 02:17 UTC and can also be started manually from GitHub Actions. It uses the pinned Supabase CLI release to export three separate files (`roles.sql`, `schema.sql`, and `data.sql`), bundles them with a manifest, uploads the bundle plus SHA-256 sidecar to a private Cloudflare R2 Standard bucket, independently downloads both objects, and verifies the archive and checksum before reporting success. It does not publish the database dump as a GitHub Actions artifact.

The workflow expects these GitHub repository Actions secrets:

| Secret | Value |
|---|---|
| `SUPABASE_BACKUP_DATABASE_URL` | PostgreSQL session-pooler connection URI with SSL; use a dedicated backup login where practical, not a value committed to source. |
| `R2_BACKUP_BUCKET` | Name of the private R2 bucket. |
| `R2_ENDPOINT_URL` | `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` (use the exact endpoint shown by Cloudflare). |
| `R2_ACCESS_KEY_ID` | R2 S3 access key ID. |
| `R2_SECRET_ACCESS_KEY` | R2 S3 secret access key. |

Create a Cloudflare R2 **Standard** bucket with public access disabled. Generate an R2 API token with **Object Read & Write** permission scoped to this bucket only. Set `R2_ENDPOINT_URL` to the account endpoint and use region `auto` (already fixed in the workflow). R2 encrypts stored objects at rest automatically; do not configure AWS `x-amz-server-side-encryption` headers, which R2 does not support. Configure a bucket lifecycle rule to delete objects under `parwa-backups/` after 30 days. Keep the access key only in GitHub Actions secrets; never send it in chat or commit it.

Cloudflare currently includes 10 GB-month of Standard storage, 1 million Class A operations and 10 million Class B operations each month, with no egress charge. This is a no-base-cost candidate at the currently observed ~36 MB database size, not a guarantee of zero cost as data or usage grows; monitor R2 usage and alerts. See the [R2 pricing page](https://developers.cloudflare.com/r2/pricing/) for current allowances and rates.

**Supabase dump format matters:** do not use raw `pg_dump` as the production Supabase backup. The Supabase CLI filters platform-managed schemas and reserved roles; the three-file export follows the documented Supabase backup method. Custom role passwords are not included in exports and must be re-established securely on a restore.

The CLI dump includes database metadata for Storage but not the binary object contents. The live project was checked and had zero Storage buckets and zero Storage objects at the time of this audit. If Storage objects are added later, add a separately verified object export/read-back/restore before relying on this workflow as a complete recovery plan.

## Implemented controls
- The scheduled GitHub Actions workflow uses Supabase CLI rather than raw `pg_dump`, pins the CLI version/action, keeps backup bundles out of GitHub artifacts, and verifies independent R2 read-back using SHA-256.
- The existing Docker Compose backup container and legacy raw-`pg_dump` runner remain for non-Supabase PostgreSQL deployments; do not use that raw-dump path as the managed Supabase production backup.
- R2 S3-compatible endpoint support and automatic at-rest encryption are documented separately; AWS SSE request headers must not be sent to R2.
- The legacy restore script verifies a portable checksum sidecar and provides a strictly no-side-effect dry-run. It is not yet the full Supabase three-file restore process; use the documented Supabase restore procedure in an isolated PostgreSQL 17/Supabase target before sign-off.

## Local verification
- `python -m pytest tests/infra/test_stage7_backup_recovery.py tests/infra/test_backup_restore_e2e.py -q --tb=short --noconftest` — **37 passed** across R2-compatible runner/restore and Supabase workflow contract checks.
- Shell syntax, Python compilation and YAML parsing checks passed. All R2 API tests use a local fake AWS CLI; they do not prove a live Cloudflare bucket or remote backup.

## Required before Stage 7 sign-off
1. Create the private Cloudflare R2 Standard bucket, bucket-scoped Object Read & Write credential, GitHub Actions secrets listed above, and a 30-day lifecycle expiry. The account and bucket are not connected in this session.
2. Manually run the new GitHub Actions backup workflow. Confirm it reports a successful independent R2 download and SHA-256 verification; preserve the workflow run and object key as evidence.
3. Restore `roles.sql`, `schema.sql` and `data.sql` into an isolated Supabase-compatible PostgreSQL 17 target. Verify extensions, schema/migration state, tenant data, RLS, auth metadata, and application smoke tests. Never restore over production.
4. Confirm there are still no Supabase Storage objects, or implement and verify a separate object export/restore before any Storage bucket is used.
5. Document and test custom database-role password recreation after restore.
6. Only after recovery succeeds, perform the legacy integration credential encryption migration; then coordinate rotation of the database password previously exposed in public Git history.

Live inventory found 20 populated integration credential rows that are not Fernet-prefixed. No credential values were read or migrated. Stage 7 remains **PARTIAL** until the real remote backup and isolated restore have passed.
