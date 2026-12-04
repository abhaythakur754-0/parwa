# PARWA Stage 7 — Backup and Recovery Safety

**Status: PARTIAL — source controls and simulated S3 verification pass; a real off-site backup and isolated restore remain required.**

## Production configuration

The Compose backup service intentionally requires `SUPABASE_BACKUP_DATABASE_URL`, `S3_BUCKET`, and `AWS_DEFAULT_REGION`; it will not silently run as a local-only production backup. Supply values through the deployment environment, not source control. Use a private bucket with Block Public Access enabled, versioning enabled, a lifecycle expiration policy aligned to retention needs, and a least-privilege identity restricted to the backup prefix. The identity needs `s3:PutObject` and `s3:GetObject` on the configured prefix. Use an instance/task IAM role where available, or inject AWS credentials through a secret manager. Never commit actual credentials.

The runner defaults to SSE-S3 (`S3_SSE=AES256`). For SSE-KMS, set `S3_SSE=aws:kms` and provide `S3_SSE_KMS_KEY_ID`; the IAM identity also needs the relevant KMS encrypt/decrypt permissions. The runner uploads the SQL dump and portable SHA-256 sidecar, downloads both objects, and verifies their contents before publishing the local backup pair. Local rotation is controlled by `BACKUP_RETENTION_COUNT`; S3 retention is controlled by the bucket lifecycle policy.

## Implemented controls
- Alpine 3.23 image with PostgreSQL 17 client tools, Bash and AWS CLI; backup service memory cap increased to 512 MiB.
- PostgreSQL client version guard; atomic lock against overlapping backup runs.
- `umask 077`, mode-0700 backup directory, mode-0600 SQL/checksum files, temporary-file publication, gzip verification, and SHA-256 sidecar containing only the portable filename.
- Encrypted S3 upload via SSE-S3 or SSE-KMS and independent remote read-back verification of both backup and checksum before local publication.
- Healthcheck rejects missing, empty, stale, corrupt, or checksum-mismatched backups.
- Restore uses `DATABASE_URL` for managed PostgreSQL, requires sidecar verification, fetches both S3 objects, makes private atomic pre-restore copies, and provides a strictly no-side-effect dry-run.
- Production Compose fails fast when the managed database URL, bucket or region are not configured.

## Local verification
- `python -m pytest tests/infra/test_stage7_backup_recovery.py tests/infra/test_backup_restore_e2e.py -q --tb=short --noconftest` — **32 passed**.
- Shell syntax, Python compilation and YAML parsing checks passed. The S3 tests use a local fake AWS CLI; they do not prove a live AWS service.

## Required before Stage 7 sign-off
1. Configure the real private S3 bucket, credentials or IAM role, versioning, and lifecycle policy. No bucket or credentials are connected in this session.
2. Build the actual Docker image and run a real PostgreSQL 17 dump; confirm the remote object and checksum from an independent environment.
3. Restore the dump into an isolated disposable PostgreSQL 17 database. Verify schema/migrations, tenant records, RLS, restricted Jarvis roles, and application smoke tests. Never restore over production.
4. Back up and restore Supabase Storage objects separately; a SQL dump contains only database metadata, not object bytes.
5. Document and test custom database-role password recreation after restore.
6. Only after recovery succeeds, perform the legacy integration credential encryption migration.

Live inventory found 20 populated integration credential rows that are not Fernet-prefixed. No credential values were read or migrated. Stage 7 remains **PARTIAL** until the real remote backup and isolated restore have passed.
