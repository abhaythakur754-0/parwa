"""Regression tests for safe Superglue database schema discovery."""

import pytest

from app.core import superglue_client
from app.api.superglue_systems import _sanitize_schema_metadata


def test_oss_database_schema_discovery_fails_closed_without_hosted_endpoint(monkeypatch):
    import asyncio

    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    result = asyncio.run(superglue_client.analyze_db_schema(
        db_connection_id="tenant_tenant-123__postgres",
        tenant_id="tenant-123",
        db_type="postgresql",
        connection_config={"host": "db.test", "readonly": True},
    ))

    assert result["success"] is False
    assert result["schema"] is None
    assert "not exposed by this Superglue OSS REST API" in result["error"]


def test_schema_persistence_removes_sample_rows_and_values():
    raw = {
        "source": "superglue",
        "summary": "Customer database",
        "tables": [{
            "name": "customers",
            "columns": [{"name": "email", "type": "text"}],
            "sample_rows": [{"email": "private@example.com"}],
        }],
    }

    safe = _sanitize_schema_metadata(raw)

    assert safe["tables"][0]["name"] == "customers"
    assert safe["tables"][0]["columns"] == [{"name": "email", "type": "text"}]
    assert "sample_rows" not in safe["tables"][0]
    assert "private@example.com" not in str(safe)



def test_schema_fingerprint_ignores_analysis_timestamp_but_tracks_structure():
    from app.core.schema_metadata import schema_fingerprint

    first = {"analyzed_at": "2026-01-01", "tables": [{"name": "orders", "columns": [{"name": "id", "type": "uuid"}]}]}
    later = {**first, "analyzed_at": "2026-01-02"}
    changed = {"analyzed_at": "2026-01-02", "tables": [{"name": "orders", "columns": [{"name": "id", "type": "text"}]}]}
    assert schema_fingerprint(first) == schema_fingerprint(later)
    assert schema_fingerprint(first) != schema_fingerprint(changed)


def test_business_data_map_groups_entities_without_assigning_source_of_truth():
    from app.core.schema_metadata import build_business_data_map

    result = build_business_data_map([{
        "id": "db-1",
        "name": "Production DB",
        "integration_type": "postgresql",
        "schema_analysis": {
            "schema_version": 2,
            "schema_hash": "abc",
            "tables": [
                {"name": "customers", "columns": [{"name": "id", "type": "uuid"}]},
                {"name": "orders", "columns": [{"name": "total", "type": "numeric"}]},
                {
                    "name": "private_table",
                    "columns": [{"name": "email", "type": "text"}],
                    "sample_rows": [{"email": "private@example.com"}],
                },
            ],
        },
    }])
    assert result["entities"]["customers"]["sources"][0]["object_name"] == "customers"
    assert result["entities"]["orders"]["sources"][0]["fields"][0]["name"] == "total"
    assert result["entities"]["customers"]["source_of_truth"] is None
    assert result["entities"]["customers"]["source_of_truth_status"] == "unassigned"
    assert result["unmapped_objects"][0]["object_name"] == "private_table"
    serialized = str(result)
    # Field names are structural schema metadata; actual sample values are private.
    assert "email" in serialized
    assert "private@example.com" not in serialized



def test_business_data_map_includes_nested_schema_objects_keys_and_relationships():
    from app.core.schema_metadata import build_business_data_map

    result = build_business_data_map([{
        "id": "db-2",
        "name": "Warehouse",
        "integration_type": "postgresql",
        "schema_analysis": {
            "schema_version": 3,
            "schema_hash": "safe-hash",
            "schemas": [{
                "name": "public",
                "tables": [
                    {
                        "name": "customers",
                        "columns": [
                            {"name": "id", "type": "uuid", "primary_key": True},
                            {"name": "account_id", "type": "uuid", "foreign_key": True},
                        ],
                    },
                    {"name": "orders", "columns": [{"name": "customer_id", "type": "uuid"}]},
                ],
                "relationships": [{
                    "source_table": "orders",
                    "source_column": "customer_id",
                    "target_table": "customers",
                    "target_column": "id",
                    "type": "many-to-one",
                    "sample_value": "must-not-appear",
                }],
            }],
        },
    }])

    customer = result["entities"]["customers"]["sources"][0]
    assert customer["schema_name"] == "public"
    assert customer["connection_status"] == "unknown"
    assert customer["read_access_evidence"] == "not_verified"
    assert customer["write_access"] == "not_probed"
    assert customer["schema_version"] == 3
    assert customer["identifiers"] == {
        "primary_keys": ["id"],
        "foreign_keys": ["account_id"],
    }
    assert result["entities"]["orders"]["sources"][0]["schema_name"] == "public"
    assert result["relationships"] == [{
        "connection_id": "db-2",
        "connection_name": "Warehouse",
        "integration_type": "postgresql",
        "connection_status": "unknown",
        "read_access_evidence": "not_verified",
        "write_access": "not_probed",
        "schema_name": "public",
        "source_table": "orders",
        "source_column": "customer_id",
        "target_table": "customers",
        "target_column": "id",
        "type": "many-to-one",
    }]
    assert "must-not-appear" not in str(result)



def test_schema_object_helpers_count_nested_tables_and_reject_empty_schema_containers():
    from app.core.schema_metadata import count_schema_objects, has_discovered_schema_objects

    empty = {"schemas": [{"name": "public", "tables": []}]}
    populated = {
        "schemas": [{
            "name": "public",
            "tables": [{"name": "customers"}],
        }],
    }

    assert has_discovered_schema_objects(empty) is False
    assert count_schema_objects(empty, "tables") == 0
    assert has_discovered_schema_objects(populated) is True
    assert count_schema_objects(populated, "tables") == 1





def test_business_data_map_reports_connection_access_evidence():
    from app.core.schema_metadata import build_business_data_map

    result = build_business_data_map([{
        "id": "db-3",
        "name": "Read-only store",
        "integration_type": "postgresql",
        "status": "verified",
        "is_readonly": True,
        "schema_analysis": {"tables": [{"name": "customers"}]},
    }])

    source = result["entities"]["customers"]["sources"][0]
    assert source["connection_status"] == "verified"
    assert source["read_access_evidence"] == "verified_at_discovery"
    assert source["write_access"] == "unsupported_read_only"
