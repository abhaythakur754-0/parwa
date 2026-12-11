"""Focused contracts for Analyzer requirements and PARWA verification."""
from types import SimpleNamespace
from app.services.integration_requirements import ANSWER_STATUSES, enrich_requirements, normalize_requirements

def test_normalizes_analyser_shapes_and_drops_unapproved_fields():
    result = normalize_requirements({"information_requirements": [{
        "requirement_id": "order-status", "name": "Order status",
        "purpose": "Support needs shipment state.",
        "platforms": ["Shopify", {"system_id": "shipstation", "name": "ShipStation"}],
        "entities": ["orders", "shipments"],
        "sample_customer": {"email": "private@example.test"},
    }]})
    assert len(result) == 1
    assert result[0]["id"] == "order-status"
    assert {item["key"] for item in result[0]["suggested_systems"]} == {"shopify", "shipstation"}
    assert result[0]["data_entities"] == ["orders", "shipments"]
    assert "sample_customer" not in result[0]

def test_customer_cannot_claim_already_connected():
    result = normalize_requirements([{"id": "refunds", "title": "Refund status",
        "customer_response": {"status": "already_connected", "notes": "forged"}}])
    assert result[0]["customer_response"] == {}
    assert "already_connected" not in ANSWER_STATUSES

def test_only_verified_integration_sets_already_connected():
    requirements = normalize_requirements([{"id": "orders", "title": "Orders",
        "suggested_systems": ["shopify"], "customer_response": {"status": "not_available"}}])
    pending = SimpleNamespace(integration_type="shopify", status="pending")
    active = SimpleNamespace(integration_type="shopify", status="active")
    verified_row = SimpleNamespace(integration_type="shopify", status="verified")
    assert enrich_requirements(requirements, [pending], [])[0]["status"] == "not_available"
    active_result = enrich_requirements(requirements, [active], [])[0]
    assert active_result["status"] == "not_available"
    assert active_result["connection_state"] == "unverified"
    verified = enrich_requirements(requirements, [verified_row], [])[0]
    assert verified["status"] == "already_connected"
    assert verified["connection_verified_by_parwa"] is True

def test_verified_schema_can_satisfy_data_need_without_new_provider():
    requirements = normalize_requirements([{"id": "orders", "title": "Order history",
        "data_entities": ["orders"], "customer_response": {"status": "available_not_connected"}}])
    verified = SimpleNamespace(status="verified", schema_analysis='{"tables":[{"name":"orders"}]}')
    unverified = SimpleNamespace(status="connected", schema_analysis='{"tables":[{"name":"orders"}]}')
    assert enrich_requirements(requirements, [], [unverified])[0]["status"] == "available_not_connected"
    assert enrich_requirements(requirements, [], [verified])[0]["status"] == "already_connected"


def test_nested_work_order_requirements_and_integration_key_alias_are_supported():
    result = normalize_requirements({"work_order": {"data_requirements": [{
        "id": "customer-profile", "title": "Customer profile",
        "integration_keys": ["hubspot"], "data_entities": ["customers", "contacts"],
    }]}})
    assert result[0]["integration_keys"] == ["hubspot"]
    assert result[0]["title"] == "Customer profile"

def test_schema_match_requires_every_declared_entity():
    requirements = normalize_requirements([{"id": "order-shipping", "title": "Order and shipping data",
        "data_entities": ["orders", "shipments"]}])
    partial = SimpleNamespace(status="verified", schema_analysis='{"tables":[{"name":"orders"}]}')
    complete = SimpleNamespace(status="verified", schema_analysis='{"tables":[{"name":"orders"},{"name":"shipments"}]}')
    assert enrich_requirements(requirements, [], [partial])[0]["status"] == "not_sure"
    matched = enrich_requirements(requirements, [], [complete])[0]
    assert matched["status"] == "already_connected"
    assert matched["connection_evidence"] == "schema_discovered"


def test_field_level_requirements_and_evidence_are_preserved():
    result = normalize_requirements([{
        "id": "refund-lookup",
        "title": "Refund lookup",
        "required_fields": ["order_id", {"name": "payment_status"}],
        "evidence_classification": "inferred",
        "evidence_references": ["ticket-12", "ticket-18"],
        "access_mode": "read_only",
        "data_freshness": "near_real_time",
        "dependencies": ["order-record"],
    }])
    assert result[0]["required_fields"] == ["order_id", "payment_status"]
    assert result[0]["evidence_classification"] == "inferred"
    assert result[0]["evidence_references"] == ["ticket-12", "ticket-18"]
    assert result[0]["access_mode"] == "read"
    assert result[0]["data_freshness"] == "near_real_time"
    assert result[0]["dependencies"] == ["order-record"]


def test_verified_database_schema_must_contain_all_required_fields():
    import json
    requirement = normalize_requirements([{
        "id": "refund-lookup", "title": "Refund lookup",
        "data_entities": ["orders"], "required_fields": ["order_id", "payment_status"],
    }])
    incomplete = SimpleNamespace(status="verified", schema_analysis=json.dumps({
        "tables": [{"name": "orders", "columns": [{"name": "order_id"}, {"name": "created_at"}]}]
    }))
    complete = SimpleNamespace(status="verified", schema_analysis=json.dumps({
        "tables": [{"name": "orders", "columns": [{"name": "order_id"}, {"name": "payment_status"}]}]
    }))
    assert enrich_requirements(requirement, [], [incomplete])[0]["status"] == "not_sure"
    matched = enrich_requirements(requirement, [], [complete])[0]
    assert matched["status"] == "already_connected"
    assert matched["data_fields_verified"] is True


def test_active_provider_needs_a_recorded_successful_health_check():
    from app.services.integration_requirements import is_integration_verified, integration_connection_state
    legacy = SimpleNamespace(status="active", settings="{}")
    checked = SimpleNamespace(status="active", settings={
        "health_check": {"success": True, "tested_at": "2026-12-11T00:00:00Z"}
    })
    assert is_integration_verified(legacy) is False
    assert integration_connection_state(legacy) == "unverified"
    assert is_integration_verified(checked) is True
    assert integration_connection_state(checked) == "verified"
