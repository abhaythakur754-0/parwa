#!/bin/sh
# ───────────────────────────────────────────────────────────
# PARWA Backup Health Check
# Verifies that the most recent backup is less than 7 hours old
# Returns 0 if healthy, 1 if unhealthy
# ───────────────────────────────────────────────────────

MAX_AGE_SECONDS=25200  # 7 hours
BACKUP_DIR="${BACKUP_DIR:-/backups}"

# Find the most recent backup file
LATEST=$(ls -1t "${BACKUP_DIR}"/parwa_backup_*.sql.gz 2>/dev/null | head -1)

if [ -z "${LATEST}" ]; then
    echo "ERROR: No backup files found in ${BACKUP_DIR}/"
    exit 1
fi

# Check file age in seconds (works on Alpine busybox)
CURRENT_EPOCH=$(date +%s)
FILE_EPOCH=$(stat -c %Y "${LATEST}" 2>/dev/null || stat -f %m "${LATEST}" 2>/dev/null)
if [ -z "${FILE_EPOCH}" ]; then
    echo "ERROR: Cannot determine backup file timestamp"
    exit 1
fi

AGE=$((CURRENT_EPOCH - FILE_EPOCH))

if [ "${AGE}" -gt "${MAX_AGE_SECONDS}" ]; then
    HOURS=$((AGE / 3600))
    echo "ERROR: Latest backup is ${HOURS} hours old (max: 7 hours)"
    echo "Latest backup: ${LATEST}"
    exit 1
fi

# Check file is non-empty
if [ ! -s "${LATEST}" ]; then
    echo "ERROR: Latest backup file is empty: ${LATEST}"
    exit 1
fi

# Verify the compressed dump and its mandatory SHA-256 sidecar.
if ! gzip -t "${LATEST}" 2>/dev/null; then
    echo "ERROR: Latest backup fails gzip integrity test: ${LATEST}"
    exit 1
fi
if [ ! -s "${LATEST}.sha256" ]; then
    echo "ERROR: Latest backup has no SHA-256 checksum: ${LATEST}"
    exit 1
fi
if ! (cd "${BACKUP_DIR}" && sha256sum -c "$(basename "${LATEST}").sha256") >/dev/null 2>&1; then
    echo "ERROR: Latest backup SHA-256 verification failed: ${LATEST}"
    exit 1
fi

HOURS=$((AGE / 3600))
MINUTES=$(((AGE % 3600) / 60))
echo "OK: Latest backup is ${HOURS}h ${MINUTES}m old — ${LATEST}"
exit 0
