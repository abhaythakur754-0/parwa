"""Regression tests for safe Superglue database schema discovery."""

import pytest

from app.api import superglue_systems

from app.core import superglue_client
from app.api.superglue_systems import _sanitize_schema_metadata


class _Response:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


class _Client:
    def __init__(self, get_response, post_response, captured):
        self.get_response = get_response
        self.post_response = post_response
        self.captured = captured

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def get(self, url, **kwargs):
        self.captured["get"] = {"url": url, **kwargs}
        return self.get_response

    async def post(self, url, **kwargs):
        self.captured["post"] = {"url": url, **kwargs}
        return self.post_response


@pytest.mark.asyncio
async def test_postgres_schema_probe_uses_tenant_system_and_read_only_metadata_query(monkeypatch):
    captured = {}
    system_id = "tenant_tenant-123__postgres"
    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(superglue_client, "_get_config", lambda: ("https://sg.test/sgapi", "admin-secret"))
    monkeypatch.setattr(superglue_client, "_session_headers", lambda: {"x-session-id": "parwa-test"})
    client = _Client(
        _Response(200, {"success": True, "data": {
            "id": system_id,
            "url": f"postgresql://<<{system_id}_username>>:<<{system_id}_password>>@db.test:5432/app",
            "credentials": {"username": "db-user", "password": "db-secret"},
        }}),
        _Response(200, {"status": "success", "data": [
            {"table_schema": "public", "table_name": "customers", "column_name": "id", "data_type": "uuid"},
            {"table_schema": "public", "table_name": "customers", "column_name": "email", "data_type": "text"},
            {"table_schema": "public", "table_name": "orders", "column_name": "id", "data_type": "uuid"},
        ], "stepResults": [{"stepId": "read_schema", "success": True}]}),
        captured,
    )
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", lambda **kwargs: client)

    result = await superglue_client.analyze_db_schema(
        db_connection_id="postgres",
        tenant_id="tenant-123",
        db_type="postgresql",
        connection_config={"host": "db.test", "readonly": True},
    )

    assert result["success"] is True
    assert result["schema"]["source"] == "superglue"
    assert len(result["schema"]["tables"]) == 2
    assert result["schema"]["tables"][0]["columns"] == [
        {"name": "id", "type": "uuid"},
        {"name": "email", "type": "text"},
    ]
    request = captured["post"]
    assert request["url"] == "https://sg.test/sgapi/v1/tools/run"
    assert request["headers"]["Authorization"] == "Bearer admin-secret"
    tool_step = request["json"]["tool"]["steps"][0]
    assert tool_step["config"]["systemId"] == system_id
    assert "information_schema.columns" in tool_step["config"]["body"]
    assert "SELECT *" not in tool_step["config"]["body"]


@pytest.mark.asyncio
async def test_sqlserver_schema_probe_uses_read_only_information_schema_query(monkeypatch):
    captured = {}
    system_id = "tenant_tenant-123__sqlserver"
    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(superglue_client, "_get_config", lambda: ("https://sg.test/sgapi", "admin-secret"))
    monkeypatch.setattr(superglue_client, "_session_headers", lambda: {"x-session-id": "parwa-test"})
    client = _Client(
        _Response(200, {"success": True, "data": {
            "id": system_id,
            "url": f"mssql://<<{system_id}_username>>:<<{system_id}_password>>@db.test:1433/app",
        }}),
        _Response(200, {"status": "success", "data": [
            {"table_schema": "dbo", "table_name": "customers", "column_name": "id", "data_type": "uniqueidentifier"},
            {"table_schema": "dbo", "table_name": "customers", "column_name": "email", "data_type": "nvarchar"},
        ], "stepResults": [{"stepId": "read_schema", "success": True}]}),
        captured,
    )
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", lambda **kwargs: client)

    result = await superglue_client.analyze_db_schema(
        db_connection_id="sqlserver", tenant_id="tenant-123",
        db_type="sqlserver", connection_config={"host": "db.test", "readonly": True},
    )

    assert result["success"] is True
    assert result["schema"]["database_type"] == "sqlserver"
    assert result["schema"]["tables"][0]["name"] == "customers"
    request = captured["post"]
    assert request["json"]["tool"]["steps"][0]["config"]["url"].startswith("mssql://")
    query = request["json"]["tool"]["steps"][0]["config"]["body"]
    assert "INFORMATION_SCHEMA.COLUMNS" in query
    assert "SELECT *" not in query


@pytest.mark.asyncio
async def test_mongodb_schema_probe_lists_collections_and_declared_fields_only(monkeypatch):
    captured = {}
    system_id = "tenant_tenant-123__mongodb"
    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)
    monkeypatch.setattr(superglue_client, "_get_config", lambda: ("https://sg.test/sgapi", "admin-secret"))
    monkeypatch.setattr(superglue_client, "_session_headers", lambda: {"x-session-id": "parwa-test"})
    client = _Client(
        _Response(200, {"success": True, "data": {
            "id": system_id,
            "url": f"mongodb://<<{system_id}_username>>:<<{system_id}_password>>@db.test:27017/app?authSource=admin",
        }}),
        _Response(200, {"status": "success", "stepResults": [{
            "stepId": "read_schema", "success": True, "data": {"collections": [{
                "name": "customers",
                "options": {"validator": {"$jsonSchema": {"properties": {
                    "email": {"bsonType": "string"},
                    "created_at": {"bsonType": "date"},
                }}}},
            }]},
        }]}),
        captured,
    )
    monkeypatch.setattr(superglue_client.httpx, "AsyncClient", lambda **kwargs: client)

    result = await superglue_client.analyze_db_schema(
        db_connection_id="mongodb", tenant_id="tenant-123",
        db_type="mongodb", connection_config={"host": "db.test", "readonly": True},
    )

    assert result["success"] is True
    assert result["schema"]["database_type"] == "mongodb"
    assert result["schema"]["collections"] == [{
        "name": "customers",
        "columns": [{"name": "email", "type": "string"}, {"name": "created_at", "type": "date"}],
    }]
    body = captured["post"]["json"]["tool"]["steps"][0]["config"]["body"]
    assert '"operation": "listCollections"' in body
    assert "sample_rows" not in str(result["schema"])


def test_database_system_url_uses_protocol_and_secret_references():
    from app.api.superglue_systems import _database_system_url

    pg = _database_system_url("tenant_company__pg", "postgresql", "db.example.test", 5432, "support")
    sql = _database_system_url("tenant_company__sql", "sqlserver", "db.example.test", 1433, "support")
    mongo = _database_system_url("tenant_company__mongo", "mongodb", "db.example.test", 27017, "support")

    assert pg.startswith("postgresql://<<tenant_company__pg_username>>:")
    assert sql.startswith("mssql://<<tenant_company__sql_username>>:")
    assert mongo.endswith("/support?authSource=admin")
    assert "db-password-value" not in pg + sql + mongo
    with pytest.raises(ValueError, match="hostname or IP"):
        _database_system_url("tenant_company__pg", "postgresql", "https://db.example.test/path", 5432, "support")
    with pytest.raises(ValueError, match="hostname or IP"):
        _database_system_url("tenant_company__pg", "postgresql", r"db\\evil.test", 5432, "support")
    with pytest.raises(ValueError, match="1 and 65535"):
        _database_system_url("tenant_company__pg", "postgresql", "db.example.test", 65536, "support")


@pytest.mark.asyncio
async def test_non_postgres_schema_probe_fails_closed_until_runtime_support_is_verified(monkeypatch):
    monkeypatch.setattr(superglue_client, "is_configured", lambda: True)

    result = await superglue_client.analyze_db_schema(
        db_connection_id="warehouse",
        tenant_id="tenant-123",
        db_type="snowflake",
        connection_config={"account": "warehouse.test", "readonly": True},
    )

    assert result["success"] is False
    assert result["schema"] is None
    assert "not yet supported" in result["error"]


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



@pytest.mark.asyncio
async def test_superglue_catalog_marks_unsupported_auth_and_database_methods():
    catalog = await superglue_systems.get_catalog()
    systems = {system["id"]: system for system in catalog.systems}

    assert systems["postgres"]["connection_supported"] is True
    assert systems["mongodb"]["connection_supported"] is True
    assert systems["sqlserver"]["connection_supported"] is True
    assert systems["gmail"]["connection_supported"] is False
    assert systems["gmail"]["unsupported_reason"]
    assert systems["mysql"]["connection_supported"] is False
    assert systems["snowflake"]["connection_supported"] is False
    assert systems["bigquery"]["connection_supported"] is False


def test_custom_provider_verification_endpoint_must_share_public_api_host(monkeypatch):
    monkeypatch.setattr(
        superglue_systems,
        "validate_public_https_url",
        lambda url, **_kwargs: url,
    )

    assert superglue_systems._validate_custom_provider_urls(
        "https://api.example.com/v1",
        "https://api.example.com/health",
    ) == (
        "https://api.example.com/v1",
        "https://api.example.com/health",
    )

    with pytest.raises(ValueError, match="same public HTTPS host"):
        superglue_systems._validate_custom_provider_urls(
            "https://api.example.com/v1",
            "https://attacker.example/collect",
        )
