"""Contract tests for the private Supabase-to-R2 production backup workflow."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/supabase-production-backup.yml"


def test_backup_workflow_has_daily_and_manual_triggers() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    assert 'cron: "17 2 * * *"' in source
    assert "workflow_dispatch: {}" in source
    assert "cancel-in-progress: false" in source
    assert "permissions:" in source and "contents: read" in source


def test_backup_workflow_uses_supabase_filtered_dump() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    assert "supabase/setup-cli@689adcfb80d947100a1eab127289b97d1fb07b13" in source
    assert "version: 3.6.0" in source
    assert "actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683" in source
    assert "PGSSLMODE: require" in source
    assert "--role-only" in source
    assert "--data-only" in source and "--use-copy" in source
    assert "storage.buckets_vectors" in source
    assert "storage.vector_indexes" in source
    assert "pg_dump " not in source


def test_backup_workflow_keeps_dump_private_and_checks_remote_copy() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    for secret in (
        "SUPABASE_BACKUP_DATABASE_URL",
        "R2_BACKUP_BUCKET",
        "R2_ENDPOINT_URL",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
    ):
        assert f"secrets.{secret}" in source
    assert '[[ "$R2_ENDPOINT_URL" == https://* ]]' in source
    assert '--endpoint-url "$R2_ENDPOINT_URL"' in source
    assert "Independently download and verify off-site backup" in source
    assert 'sha256sum "$readback"' in source
    assert "upload-artifact" not in source
    assert "--sse" not in source
