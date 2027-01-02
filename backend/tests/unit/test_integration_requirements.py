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


def test_normalizes_database_and_policy_knowledge_gap_collections():
    result = normalize_requirements({
        "database_requirements": [{
            "id": "orders-db", "db_key": "orders", "suggested_type": "postgresql",
            "data_entities": ["orders"], "required_fields": ["order_id"],
        }],
        "knowledge_gaps": [{
            "id": "refund-policy", "policy_name": "Refund policy",
            "what_is_missing": "The approved refund window and exceptions.",
            "evidence_classification": "observed",
        }],
    })
    by_id = {item["id"]: item for item in result}
    assert by_id["orders-db"]["requirement_kind"] == "database"
    assert by_id["orders-db"]["database_type"] == "postgresql"
    assert by_id["refund-policy"]["requirement_kind"] == "knowledge"
    assert by_id["refund-policy"]["title"] == "Refund policy"
    assert by_id["refund-policy"]["description"] == "The approved refund window and exceptions."


def test_schema_fields_must_belong_to_the_required_entity_and_same_database():
    import json
    requirement = normalize_requirements([{
        "id": "order-lookup", "title": "Order lookup",
        "data_entities": ["orders"], "required_fields": ["order_id", "payment_status"],
    }])
    unrelated_fields = SimpleNamespace(status="verified", schema_analysis=json.dumps({
        "tables": [
            {"name": "orders", "columns": [{"name": "order_id"}]},
            {"name": "customers", "columns": [{"name": "payment_status"}]},
        ]
    }))
    split_databases = [
        SimpleNamespace(status="verified", schema_analysis=json.dumps({
            "tables": [{"name": "orders", "columns": [{"name": "order_id"}]}]
        })),
        SimpleNamespace(status="verified", schema_analysis=json.dumps({
            "tables": [{"name": "orders", "columns": [{"name": "payment_status"}]}]
        })),
    ]
    assert enrich_requirements(requirement, [], [unrelated_fields])[0]["status"] == "not_sure"
    assert enrich_requirements(requirement, [], split_databases)[0]["status"] == "not_sure"


def test_verified_provider_does_not_claim_unverified_fields_or_write_permissions():
    requirements = normalize_requirements([
        {"id": "orders-fields", "title": "Order fields", "integration_keys": ["shopify"],
         "data_entities": ["orders"], "required_fields": ["order_id"]},
        {"id": "refund-write", "title": "Refund capability", "integration_keys": ["stripe"],
         "access_mode": "write"},
    ])
    integrations = [
        SimpleNamespace(integration_type="shopify", status="verified"),
        SimpleNamespace(integration_type="stripe", status="verified"),
    ]
    result = {item["id"]: item for item in enrich_requirements(requirements, integrations, [])}
    assert result["orders-fields"]["status"] == "not_sure"
    assert result["orders-fields"]["connection_state"] == "provider_verified_data_unconfirmed"
    assert result["refund-write"]["status"] == "not_sure"
    assert result["refund-write"]["connection_state"] == "provider_verified_permissions_unconfirmed"



def test_database_requirement_only_matches_a_verified_connection_of_the_requested_type():
    requirements = normalize_requirements({"database_requirements": [{
        "id": "orders-db", "title": "Orders database", "database_type": "mysql",
        "data_entities": ["orders"], "required_fields": ["order_id"],
    }]})
    postgres = SimpleNamespace(
        status="verified", db_type="postgresql",
        schema_analysis='{"tables":[{"name":"orders","columns":[{"name":"order_id"}]}]}',
    )
    mysql = SimpleNamespace(
        status="verified", db_type="mysql",
        schema_analysis='{"tables":[{"name":"orders","columns":[{"name":"order_id"}]}]}',
    )
    assert enrich_requirements(requirements, [], [postgres])[0]["status"] == "not_sure"
    assert enrich_requirements(requirements, [], [mysql])[0]["status"] == "already_connected"


def test_is_integration_verified_accepts_serialized_or_dict_tenant_rows():
    from app.services.integration_requirements import is_integration_verified
    assert is_integration_verified({"status": "active", "settings": {}}) is False
    assert is_integration_verified({
        "status": "active",
        "settings": {"health_check": {"success": True, "tested_at": "2026-12-11T00:00:00Z"}},
    }) is True



def test_integration_api_response_exposes_parwa_verification_evidence():
    from app.api.integrations import IntegrationResponse

    response = IntegrationResponse(
        id="integration-1",
        company_id="tenant-1",
        type="shopify",
        name="Shopify store",
        status="active",
        is_verified=True,
        config={},
        created_at="2026-12-11T00:00:00Z",
    )
    assert response.is_verified is True



def test_field_only_requirement_requires_all_fields_on_one_entity():
    requirements = normalize_requirements([{
        "id": "refund-lookup", "title": "Refund lookup",
        "required_fields": ["order_id", "payment_status"],
    }])
    split = SimpleNamespace(status="verified", schema_analysis=(
        '{"tables":['
        '{"name":"orders","columns":[{"name":"order_id"}]},'
        '{"name":"payments","columns":[{"name":"payment_status"}]}'
        ']}'
    ))
    together = SimpleNamespace(status="verified", schema_analysis=(
        '{"tables":[{"name":"orders","columns":['
        '{"name":"order_id"},{"name":"payment_status"}]}]}'
    ))
    assert enrich_requirements(requirements, [], [split])[0]["status"] == "not_sure"
    assert enrich_requirements(requirements, [], [together])[0]["status"] == "already_connected"


def test_schema_discovery_does_not_satisfy_near_real_time_data_freshness():
    requirements = normalize_requirements([{
        "id": "order-tracking", "title": "Live order tracking",
        "required_fields": ["order_id", "tracking_number"],
        "data_freshness": "near_real_time",
    }])
    schema = SimpleNamespace(status="verified", schema_analysis=(
        '{"tables":[{"name":"orders","columns":['
        '{"name":"order_id"},{"name":"tracking_number"}]}]}'
    ))
    result = enrich_requirements(requirements, [], [schema])[0]
    assert result["status"] == "not_sure"
    assert result["data_fields_verified"] is True
    assert result["connection_state"] == "schema_discovered_freshness_unconfirmed"

def test_knowledge_gap_is_not_satisfied_by_provider_or_linked_document_alone():
    provider = SimpleNamespace(integration_type="notion", status="verified")
    requirement = normalize_requirements({"knowledge_gaps": [{
        "id": "refund-policy",
        "policy_name": "Refund policy",
        "integration_keys": ["notion"],
    }]})
    connected = enrich_requirements(requirement, [provider], [])[0]
    assert connected["status"] == "not_sure"
    assert connected["connection_state"] == "provider_verified_knowledge_unconfirmed"
    assert connected["connection_verified_by_parwa"] is False

    # External Analyser output cannot inject PARWA-owned document links.
    untrusted = normalize_requirements({"knowledge_gaps": [{
        "id": "refund-policy",
        "policy_name": "Refund policy",
        "integration_keys": ["notion"],
        "linked_document_ids": ["foreign-document"],
    }]})
    assert untrusted[0]["linked_document_ids"] == []

    linked_requirement = normalize_requirements({"knowledge_gaps": [{
        "id": "refund-policy",
        "policy_name": "Refund policy",
        "integration_keys": ["notion"],
        "linked_document_ids": ["document-1"],
    }]}, allow_linked_documents=True)
    linked = enrich_requirements(linked_requirement, [provider], [])[0]
    assert linked["linked_document_ids"] == ["document-1"]
    assert linked["status"] == "not_sure"
    assert linked["connection_state"] == "knowledge_documents_linked_unverified"
    assert linked["connection_verified_by_parwa"] is False

def test_knowledge_document_link_api_enforces_tenant_and_ready_state():
    from datetime import datetime, timezone
    import pytest
    from fastapi import HTTPException
    from app.api.integrations import (
        IntegrationRequirementAnswerRequest,
        api_answer_integration_requirement,
    )

    class FakeQuery:
        def __init__(self, rows):
            self.rows = list(rows)
            self.conditions = []

        def filter(self, *conditions):
            self.conditions.extend(conditions)
            return self

        def order_by(self, *_args):
            return self

        def limit(self, *_args):
            return self

        def _filtered(self):
            rows = list(self.rows)
            for condition in self.conditions:
                key = getattr(getattr(condition, "left", None), "key", None)
                right = getattr(condition, "right", None)
                value = getattr(right, "value", None)
                operator = getattr(getattr(condition, "operator", None), "__name__", "")
                if key == "company_id" and operator == "eq":
                    rows = [row for row in rows if row.company_id == value]
                elif key == "id" and operator == "in_op":
                    rows = [row for row in rows if row.id in value]
                elif key == "status" and operator == "eq":
                    rows = [row for row in rows if row.status == value]
                elif key == "chunk_count" and operator == "gt":
                    rows = [row for row in rows if (row.chunk_count or 0) > value]
            return rows

        def first(self):
            rows = self._filtered()
            return rows[0] if rows else None

        def all(self):
            return self._filtered()

    class FakeDB:
        def __init__(self, analysis, documents):
            self.analysis = analysis
            self.documents = documents
            self.committed = False

        def query(self, model):
            if model.__name__ == "CRMAnalysisResult":
                return FakeQuery([self.analysis])
            if model.__name__ in {"Integration", "DBConnection"}:
                return FakeQuery([])
            if model.__name__ == "KnowledgeDocument":
                return FakeQuery(self.documents)
            raise AssertionError(f"Unexpected query model: {model.__name__}")

        def commit(self):
            self.committed = True

        def refresh(self, _record):
            return None

    def make_analysis():
        now = datetime.now(timezone.utc)
        return SimpleNamespace(
            id="analysis-1",
            company_id="tenant-a",
            analyzed_at=now,
            created_at=now,
            data_profile={"crm_analyser_completed": True},
            integration_requirements=[{
                "id": "refund-policy",
                "title": "Refund policy",
                "requirement_kind": "knowledge",
                "source_kind": "document",
                "customer_response": {"status": "not_sure"},
            }],
        )

    user = SimpleNamespace(company_id="tenant-a", role="owner")
    body = IntegrationRequirementAnswerRequest(
        status="not_sure",
        document_ids=["doc-1"],
    )

    invalid_documents = [
        SimpleNamespace(
            id="doc-1", company_id="tenant-b", status="completed",
            chunk_count=3, filename="foreign.pdf",
        ),
        SimpleNamespace(
            id="doc-1", company_id="tenant-a", status="processing",
            chunk_count=3, filename="processing.pdf",
        ),
        SimpleNamespace(
            id="doc-1", company_id="tenant-a", status="completed",
            chunk_count=0, filename="empty.pdf",
        ),
    ]
    for document in invalid_documents:
        db = FakeDB(make_analysis(), [document])
        with pytest.raises(HTTPException) as exc:
            api_answer_integration_requirement("refund-policy", body, user, db)
        assert exc.value.status_code == 422
        assert db.committed is False

    ready_document = SimpleNamespace(
        id="doc-1", company_id="tenant-a", status="completed",
        chunk_count=3, filename="refund-policy.pdf",
    )
    db = FakeDB(make_analysis(), [ready_document])
    result = api_answer_integration_requirement("refund-policy", body, user, db)
    requirement = result["requirement"]
    assert db.committed is True
    assert requirement["linked_document_ids"] == ["doc-1"]
    assert requirement["linked_documents"] == [{
        "id": "doc-1",
        "filename": "refund-policy.pdf",
    }]
    assert requirement["status"] == "not_sure"
    assert requirement["connection_verified_by_parwa"] is False

def test_onboarding_builder_requires_completed_external_analyser_result():
    import asyncio
    import pytest
    from fastapi import HTTPException
    from app.api import onboarding_build

    analysis = SimpleNamespace(
        id="analysis-pending",
        company_id="tenant-a",
        data_profile={"recommended_agents": []},
    )

    class Query:
        def filter(self, *_conditions):
            return self

        def order_by(self, *_columns):
            return self

        def first(self):
            return analysis

    class FakeDB:
        def query(self, model):
            if model is onboarding_build.CRMAnalysisResult:
                return Query()
            raise AssertionError(f"Unexpected query before Analyzer completion: {model!r}")

    with pytest.raises(HTTPException) as exc:
        asyncio.run(onboarding_build.trigger_build(
            onboarding_build.TriggerBuildRequest(analysis_result_id="analysis-pending"),
            user=SimpleNamespace(company_id="tenant-a"),
            db=FakeDB(),
        ))

    assert exc.value.status_code == 409


def test_onboarding_builder_rejects_active_integration_without_verification(monkeypatch):
    import asyncio
    from contextlib import asynccontextmanager

    import pytest
    from fastapi import HTTPException
    from app.api import onboarding_build
    from database.models.integration import DBConnection, Integration

    analysis = SimpleNamespace(
        id="analysis-1",
        company_id="tenant-a",
        data_profile={
            "crm_analyser_completed": True,
            "recommended_agents": [{
                "name": "Order Specialist",
                "capabilities": ["order_status"],
            }],
        },
    )
    unverified_integration = SimpleNamespace(
        id="integration-1",
        company_id="tenant-a",
        integration_type="shopify",
        name="Store",
        status="active",
        settings="{}",
    )

    class Query:
        def __init__(self, rows):
            self.rows = list(rows)

        def filter(self, *_conditions):
            return self

        def order_by(self, *_columns):
            return self

        def first(self):
            return self.rows[0] if self.rows else None

        def all(self):
            return list(self.rows)

    class FakeDB:
        def query(self, model):
            if model is onboarding_build.CRMAnalysisResult:
                return Query([analysis])
            if model is Integration:
                return Query([unverified_integration])
            if model is DBConnection or model is onboarding_build.AIAgentAssignment:
                return Query([])
            raise AssertionError(f"Unexpected query model: {model!r}")

        def add(self, _row):
            return None

        def commit(self):
            return None

        def refresh(self, _row):
            return None

    generated = []

    @asynccontextmanager
    async def no_lock(_key):
        yield

    async def generate_tool(**kwargs):
        generated.append(kwargs)
        return {"success": False, "error": "synthetic test result"}

    monkeypatch.setattr(onboarding_build, "agent_tool_lock", no_lock)
    monkeypatch.setattr(onboarding_build, "generate_tool_for_agent", generate_tool)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(onboarding_build.trigger_build(
            onboarding_build.TriggerBuildRequest(analysis_result_id="analysis-1"),
            user=SimpleNamespace(company_id="tenant-a"),
            db=FakeDB(),
        ))

    assert exc.value.status_code == 409
    assert generated == []
