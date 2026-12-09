"""Pure contract tests for the live Superglue tenant-isolation probe."""

import importlib.util
from pathlib import Path

import pytest


SCRIPT_PATH = Path(__file__).resolve().parents[3] / "scripts" / "superglue_tenant_isolation_smoke.py"
SPEC = importlib.util.spec_from_file_location("superglue_tenant_isolation_smoke", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


def test_superglue_connection_payload_extracts_connection_id():
    payload = {
        "success": True,
        "data": {
            "id": "connection-123",
            "systemId": "parwa-readiness",
            "credentialKeys": [{"key": "api_key", "hasValue": True}],
        },
    }

    result = smoke._connection_details(payload)

    assert result["id"] == "connection-123"
    assert result["systemId"] == "parwa-readiness"


def test_superglue_connection_list_accepts_documented_collection_envelope():
    payload = {
        "success": True,
        "data": {
            "connections": [
                {"id": "connection-a", "systemId": "example"},
                {"id": "connection-b", "systemId": "example"},
            ],
        },
    }

    assert [row["id"] for row in smoke._list_items(payload, "connections")] == [
        "connection-a",
        "connection-b",
    ]


def test_superglue_connection_status_requires_connection_id():
    with pytest.raises(RuntimeError, match="connection ID"):
        smoke._connection_details({"data": {"credentialKeys": []}})
