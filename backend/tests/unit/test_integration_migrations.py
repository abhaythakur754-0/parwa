"""Database migration contracts for integration readiness state."""

import importlib.util
import sys
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def _load_migration():
    path = (
        Path(__file__).resolve().parents[2]
        / "database" / "alembic" / "versions"
        / "058_integration_requirements.py"
    )
    spec = importlib.util.spec_from_file_location("migration_058", path)
    migration = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = migration
    spec.loader.exec_module(migration)
    return migration


def test_integration_requirements_migration_adds_json_column_once():
    migration = _load_migration()
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE crm_analysis_results (id VARCHAR(36) PRIMARY KEY)"
        ))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
        columns = {column["name"]: column for column in inspect(connection).get_columns("crm_analysis_results")}

    assert "integration_requirements" in columns
    assert columns["integration_requirements"]["nullable"] is False
    engine.dispose()
