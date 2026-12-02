"""Regression checks for the forward escalation-vault payload migration."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "database"
    / "alembic"
    / "versions"
    / "052_escalation_vault_payload_columns.py"
)
_SPEC = importlib.util.spec_from_file_location("migration_052", _MIGRATION_PATH)
_MIGRATION = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(_MIGRATION)


def test_migration_052_skips_sqlite():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            _MIGRATION.upgrade()


def test_migration_052_adds_all_adapter_payload_columns(monkeypatch):
    bind = MagicMock()
    bind.dialect.name = "postgresql"
    statements = []
    monkeypatch.setattr(_MIGRATION.op, "get_bind", lambda: bind)
    monkeypatch.setattr(
        _MIGRATION.op,
        "execute",
        lambda statement: statements.append(str(statement)),
    )

    _MIGRATION.upgrade()
    sql = "\n".join(statements)

    assert "ALTER TABLE public.parwa_escalation_vault" in sql
    for column in (
        "original_query TEXT",
        "action_details TEXT",
        "knowledge_context TEXT",
        "customer_context TEXT",
        "human_guidance TEXT",
        "reprocess_result TEXT",
        "reprocess_technique_log TEXT",
        "crm_ticket_id VARCHAR(255)",
        "crm_response TEXT",
    ):
        assert f"ADD COLUMN IF NOT EXISTS {column}" in sql
    assert "ix_parwa_escalation_vault_tenant_status" in sql
    assert "(tenant_id, human_status, reprocess_status)" in sql
