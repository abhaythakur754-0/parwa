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
