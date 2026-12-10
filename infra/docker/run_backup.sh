#!/bin/bash
# PARWA Backup Runner — create, verify, and optionally publish one PostgreSQL dump.
set -euo pipefail
umask 077

: "${DATABASE_URL:?DATABASE_URL is required}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION="${BACKUP_RETENTION_COUNT:-7}"
MIN_PG_DUMP_MAJOR="${MIN_PG_DUMP_MAJOR:-17}"
TIMESTAMP=$(date -u '+%Y%m%d_%H%M%S')
BACKUP_FILE="${BACKUP_DIR}/parwa_backup_${TIMESTAMP}.sql.gz"
TEMP_FILE="${BACKUP_FILE}.tmp"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"
CHECKSUM_TEMP="${CHECKSUM_FILE}.tmp"
LOCK_DIR="${BACKUP_DIR}/.backup.lock"
REMOTE_VERIFY="${BACKUP_DIR}/.remote_verify_${TIMESTAMP}.sql.gz"
REMOTE_CHECKSUM="${REMOTE_VERIFY}.sha256"

log() { echo "[$(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"; }
fail() { log "ERROR: $*" >&2; exit 1; }

case "${RETENTION}" in
    ''|*[!0-9]*) fail "BACKUP_RETENTION_COUNT must be a positive integer" ;;
esac
[ "${RETENTION}" -ge 1 ] || fail "BACKUP_RETENTION_COUNT must be at least 1"
case "${MIN_PG_DUMP_MAJOR}" in
    ''|*[!0-9]*) fail "MIN_PG_DUMP_MAJOR must be a positive integer" ;;
esac

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"
if ! mkdir "${LOCK_DIR}" 2>/dev/null; then
    fail "Another backup run holds ${LOCK_DIR}; refusing concurrent execution"
fi
cleanup() {
    rm -f "${TEMP_FILE}" "${CHECKSUM_TEMP}" "${REMOTE_VERIFY}" "${REMOTE_CHECKSUM}"
    rmdir "${LOCK_DIR}" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

# pg_dump refuses to dump a server with a newer major version. PARWA's
# production Supabase database is PostgreSQL 17, so require client >= 17.
PG_DUMP_VERSION=$(pg_dump --version) || fail "Unable to determine pg_dump version"
PG_DUMP_MAJOR=$(printf '%s\n' "${PG_DUMP_VERSION}" | sed -E 's/.* ([0-9]+)(\..*)?$/\1/')
case "${PG_DUMP_MAJOR}" in
    ''|*[!0-9]*) fail "Unable to parse pg_dump version: ${PG_DUMP_VERSION}" ;;
esac
[ "${PG_DUMP_MAJOR}" -ge "${MIN_PG_DUMP_MAJOR}" ] || fail "${PG_DUMP_VERSION} is too old; PostgreSQL ${MIN_PG_DUMP_MAJOR}+ client required"

log "Starting PostgreSQL ${PG_DUMP_MAJOR} logical backup..."
if ! pg_dump --format=plain --clean --if-exists --no-owner --no-acl "${DATABASE_URL}" | gzip -c > "${TEMP_FILE}"; then
    fail "pg_dump or gzip failed; incomplete backup discarded"
fi
[ -s "${TEMP_FILE}" ] || fail "Backup output is empty"
gzip -t "${TEMP_FILE}" || fail "Backup gzip integrity check failed"
SHA256=$(sha256sum "${TEMP_FILE}" | awk '{print $1}')
printf '%s  %s\n' "${SHA256}" "$(basename "${BACKUP_FILE}")" > "${CHECKSUM_TEMP}"
chmod 600 "${TEMP_FILE}" "${CHECKSUM_TEMP}"

# When configured, upload BOTH objects with server-side encryption and
# download them again to prove the off-site copy and sidecar are readable.
# Production Compose requires S3_BUCKET and AWS_DEFAULT_REGION; local runs
# without them remain explicitly local-only and are not production backups.
if [ -n "${S3_BUCKET:-}" ]; then
    command -v aws >/dev/null 2>&1 || fail "S3_BUCKET is set but AWS CLI is not installed"
    AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-${AWS_REGION:-}}"
    [ -n "${AWS_DEFAULT_REGION}" ] || fail "AWS_DEFAULT_REGION is required when S3_BUCKET is set"
    export AWS_DEFAULT_REGION
    S3_PREFIX="${S3_PREFIX:-parwa-backups}"
    S3_PREFIX="${S3_PREFIX#/}"
    if [ -n "${S3_PREFIX}" ]; then
        S3_URI="s3://${S3_BUCKET}/${S3_PREFIX}/$(basename "${BACKUP_FILE}")"
    else
        S3_URI="s3://${S3_BUCKET}/$(basename "${BACKUP_FILE}")"
    fi
    S3_SSE="${S3_SSE:-AES256}"

    upload_s3_object() {
        source_file="$1"
        destination_uri="$2"
        case "${S3_SSE}" in
            AES256)
                aws s3 cp "${source_file}" "${destination_uri}" --sse AES256 --only-show-errors
                ;;
            aws:kms)
                [ -n "${S3_SSE_KMS_KEY_ID:-}" ] || fail "S3_SSE_KMS_KEY_ID is required when S3_SSE=aws:kms"
                aws s3 cp "${source_file}" "${destination_uri}" --sse aws:kms --sse-kms-key-id "${S3_SSE_KMS_KEY_ID}" --only-show-errors
                ;;
            *)
                fail "S3_SSE must be AES256 or aws:kms"
                ;;
        esac
    }

    log "Uploading encrypted off-site backup to ${S3_URI}..."
    upload_s3_object "${TEMP_FILE}" "${S3_URI}"
    upload_s3_object "${CHECKSUM_TEMP}" "${S3_URI}.sha256"

    aws s3 cp "${S3_URI}" "${REMOTE_VERIFY}" --only-show-errors || fail "Unable to read back uploaded S3 backup"
    aws s3 cp "${S3_URI}.sha256" "${REMOTE_CHECKSUM}" --only-show-errors || fail "Unable to read back uploaded S3 checksum"
    gzip -t "${REMOTE_VERIFY}" || fail "Uploaded S3 backup failed gzip integrity check"
    REMOTE_SHA256=$(sha256sum "${REMOTE_VERIFY}" | awk '{print $1}')
    SIDECAR_SHA256=$(awk 'NR == 1 {print $1}' "${REMOTE_CHECKSUM}")
    [ "${REMOTE_SHA256}" = "${SHA256}" ] || fail "Uploaded S3 backup SHA-256 does not match local backup"
    [ "${SIDECAR_SHA256}" = "${SHA256}" ] || fail "Uploaded S3 checksum sidecar does not match local backup"
    log "Encrypted S3 backup and checksum independently downloaded and verified"
else
    log "WARNING: S3_BUCKET is not configured; this copy exists only on the local backup volume"
fi

# Publish the local pair only after successful integrity verification and,
# where configured, successful S3 read-back verification.
mv "${TEMP_FILE}" "${BACKUP_FILE}"
mv "${CHECKSUM_TEMP}" "${CHECKSUM_FILE}"
chmod 600 "${BACKUP_FILE}" "${CHECKSUM_FILE}"
SIZE=$(du -h "${BACKUP_FILE}" | cut -f1)
log "Verified backup created: ${BACKUP_FILE} (${SIZE}; SHA-256 ${SHA256})"

BACKUP_COUNT=$(find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'parwa_backup_*.sql.gz' | wc -l | tr -d ' ')
if [ "${BACKUP_COUNT}" -gt "${RETENTION}" ]; then
    REMOVE_COUNT=$((BACKUP_COUNT - RETENTION))
    log "Rotating local backups; removing ${REMOVE_COUNT} old backup(s)"
    find "${BACKUP_DIR}" -maxdepth 1 -type f -name 'parwa_backup_*.sql.gz' \
        | sort | head -n "${REMOVE_COUNT}" \
        | while IFS= read -r old_file; do
            [ -n "${old_file}" ] || continue
            rm -f "${old_file}" "${old_file}.sha256"
            log "Removed old local backup: ${old_file}"
        done
fi

log "Backup complete; ${BACKUP_COUNT} local backup(s) present."
