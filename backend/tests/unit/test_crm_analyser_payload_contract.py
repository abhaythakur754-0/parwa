"""CRM Analyzer recommends providers; PARWA owns connection status."""

from pathlib import Path

import pytest
import httpx

from app.core import crm_analyser_client


@pytest.mark.asyncio
async def test_external_analyser_receives_no_parwa_connection_status_and_returns_rich_recommendations(monkeypatch):
    captured = []
    captured_headers = []

    class Response:
        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            return None

        def json(self):
            return self.body

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, json, headers=None):
            captured.append(json)
            captured_headers.append(headers)
            return Response({"request_id": "req-test"})

        async def get(self, url, params, headers=None):
            captured_headers.append(headers)
            return Response({
                "status": {
                    "status": "completed",
                    "result": {
                        "tickets_scanned": 1,
                        "integrations_needed": [
                            {
                                "integration_key": "shopify",
                                "name": "Shopify",
                                "category": "ecommerce",
                                "priority": "high",
                                "reason": "Order status questions are common",
                                "business_impact": "Give support staff order context",
                                "how_to_connect": "Authorize the Shopify store",
                                "already_connected": False,
                            }
                        ],
                        "analysis_summary": "Analyzed 1 ticket and identified Shopify.",
                        "catalogs": [{"integration_key": "shopify", "available": True, "operations": ["list orders"]}],
                        "work_order": {
                            "integrations": ["shopify"],
                            "agents": [],
                            "tools": [],
                        },
                    },
                },
            })

    monkeypatch.setattr(crm_analyser_client, "get_crm_analyser_url", lambda: "https://analyser.test")
    monkeypatch.setenv("CRM_ANALYSER_API_KEY", "test-analyser-key")
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    result = await crm_analyser_client.analyze_crm_external(
        tickets=[{"subject": "Where is my order?"}],
        company_name="Example tenant",
        poll_interval=0,
        max_poll_attempts=1,
    )

    assert captured[0]["data"]["connected_integrations"] == []
    assert result["integrations"] == ["shopify"]
    assert result["integrations_needed"][0]["category"] == "ecommerce"
    assert result["integrations_needed"][0]["business_impact"] == "Give support staff order context"
    assert result["catalogs"][0]["operations"] == ["list orders"]
    assert captured_headers == [
        {"Authorization": "Bearer test-analyser-key"},
        {"Authorization": "Bearer test-analyser-key"},
    ]


def test_integrations_endpoint_keeps_connection_status_on_the_parwa_side():
    backend_root = Path(__file__).resolve().parents[2]
    endpoint_source = (backend_root / "app/api/integrations.py").read_text(encoding="utf-8")
    client_source = (backend_root / "app/core/crm_analyser_client.py").read_text(encoding="utf-8")
    assert "connected_integrations=connected_keys" not in endpoint_source
    assert '"connected_integrations": []' in client_source
    assert "is_integration_verified(connection)" in endpoint_source
    assert 'Integration.status.in_(["active", "verified"])' not in endpoint_source
    assert '"connected_integrations": connected_list' not in client_source


def test_analyser_keeps_integration_and_agent_recommendations_separate():
    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/integrations.py").read_text(encoding="utf-8")
    assert 'result.get("integrations", [])' in source
    assert 'result.get("integrations_needed")' in source
    assert 'result.get("agents")' in source
    assert '"recommended_agents": recommended_agents' in source
    assert '"system_id": system_id' in source
    assert "system_id = _system_id(str(raw_system_id or raw_name))" in source


def test_analyser_recommendations_are_kept_and_parwa_joins_status_after_analysis():
    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/integrations.py").read_text(encoding="utf-8")
    assert "if system_id in connected_keys:" not in source
    assert "if _system_id(name) not in connected_keys" not in source
    assert '"already_connected": is_connected' in source
    assert '"connection_status": connection.status if connection else "not_connected"' in source
    assert 'if system_id in connected_keys:' not in source
    assert 'starter_integrations = ("Stripe", "Shopify", "Gmail", "Slack")' not in source


def test_agent_builder_uses_agent_capabilities_not_integration_names():
    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/onboarding_build.py").read_text(encoding="utf-8")
    assert 'analysis_profile.get("crm_analyser_completed") is not True' in source
    assert 'analysis_profile.get("recommended_agents")' in source
    assert 'for name, capabilities in STARTER_AGENT_PACK.items()' in source
    assert 'available_names' not in source
    assert 'Integration.status.in_(["verified", "active"])' in source
    assert "is_integration_verified(item)" in source


def test_ticket_reply_tool_requires_ticket_id_and_response_body():
    from app.api.onboarding_build import _validate_platform_tool_schema

    valid = {
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket_id": {"type": "string"},
                "response_body": {"type": "string"},
            },
            "required": ["ticket_id", "response_body"],
        }
    }
    assert _validate_platform_tool_schema("Ticket Reply Specialist", valid) is None

    invalid = {
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket_id": {"type": "string"},
                "response_body": {"type": "string"},
            },
            "required": ["ticket_id"],
        }
    }
    assert "response body" in _validate_platform_tool_schema(
        "Ticket Reply Specialist", invalid
    )


def test_escalation_tool_requires_private_note_and_status():
    from app.api.onboarding_build import _validate_platform_tool_schema

    valid = {
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket_id": {"type": "string"},
                "internal_note": {"type": "string"},
                "status": {"type": "string"},
            },
            "required": ["ticket_id", "internal_note", "status"],
        }
    }
    assert _validate_platform_tool_schema("Ticket Escalation Specialist", valid) is None



def test_crm_analyser_requires_explicit_https_endpoint(monkeypatch):
    monkeypatch.setenv("CRM_ANALYSER_URL", "")
    assert crm_analyser_client.get_crm_analyser_url() == ""

    monkeypatch.setenv("CRM_ANALYSER_URL", "http://public-analyser.example")
    assert crm_analyser_client.get_crm_analyser_url() == ""

    monkeypatch.setenv("CRM_ANALYSER_URL", "https://analyser.example/")
    assert crm_analyser_client.get_crm_analyser_url() == "https://analyser.example"



@pytest.mark.asyncio
async def test_analyser_does_not_send_customer_tickets_without_api_key(monkeypatch):
    monkeypatch.setattr(crm_analyser_client, "get_crm_analyser_url", lambda: "https://analyser.test")
    monkeypatch.setenv("CRM_ANALYSER_API_KEY", "")

    def unexpected_client(*args, **kwargs):
        raise AssertionError("analyser network call must not happen without authentication")

    monkeypatch.setattr(httpx, "AsyncClient", unexpected_client)
    result = await crm_analyser_client.analyze_crm_external(
        tickets=[{"subject": "private customer issue"}],
        poll_interval=0,
        max_poll_attempts=1,
    )

    assert "CRM_ANALYSER_API_KEY not configured" in result["error"]
    # No analyser received or processed the ticket because auth was absent.
    assert result["tickets_scanned"] == 0



def test_analyser_unavailable_does_not_persist_or_build_from_fallback_context():
    backend_root = Path(__file__).resolve().parents[2]
    integrations_source = (backend_root / "app/api/integrations.py").read_text(encoding="utf-8")
    builder_source = (backend_root / "app/api/onboarding_build.py").read_text(encoding="utf-8")

    failed_analysis_guard = integrations_source.index("if result.get(\"error\")")
    analysis_persistence = integrations_source.index("analysis_record = CRMAnalysisResult(")
    assert "not isinstance(result.get(\"full_result\"), dict)" in integrations_source
    assert "raise HTTPException(" in integrations_source[failed_analysis_guard:analysis_persistence]
    assert integrations_source.index("crm_analyser_completed") < analysis_persistence
    assert 'analysis_profile.get("crm_analyser_completed") is not True' in builder_source
    assert '"crm_analyser_completed": True' in integrations_source


def test_no_unrelated_provider_recommendations_are_invented_without_analyzer_results():
    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/integrations.py").read_text(encoding="utf-8")
    assert 'starter_integrations = ("Stripe", "Shopify", "Gmail", "Slack")' not in source
    assert "No ticket history was available to analyze" in source


def test_stored_analyzer_recommendations_refresh_parwa_connection_status():
    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/integrations.py").read_text(encoding="utf-8")
    stored_endpoint = source.split('async def api_get_stored_analysis', 1)[1]
    assert "is_integration_verified(connection)" in stored_endpoint
    assert 'recommendation["already_connected"] = verified' in stored_endpoint
    assert 'Integration.status.in_(["active", "verified"])' not in stored_endpoint
    assert '"connected_integrations": [' in stored_endpoint


def test_onboarding_analyzer_enqueue_does_not_send_parwa_connection_inventory():
    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/onboarding_recommendations.py").read_text(encoding="utf-8")
    assert '"connected_integrations": []' in source
    assert 'connected_integrations": connected_names' not in source
    assert 'headers={"Authorization": f"Bearer {api_key}"}' in source
    assert 'CRM_ANALYSER_API_KEY not configured' in source


def test_ticket_collection_is_bounded_bulk_loaded_and_contact_minimized(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from app.core import crm_analyser_client
    from database.models import tickets as ticket_models

    class Column:
        def __eq__(self, other):
            return ("eq", other)

        def __ge__(self, other):
            return ("ge", other)

        def in_(self, values):
            return ("in", tuple(values))

        def asc(self):
            return "asc"

        def desc(self):
            return "desc"

    class FakeTicket:
        company_id = Column()
        created_at = Column()

    class FakeTicketMessage:
        ticket_id = Column()
        role = Column()
        created_at = Column()

    monkeypatch.setattr(ticket_models, "Ticket", FakeTicket)
    monkeypatch.setattr(ticket_models, "TicketMessage", FakeTicketMessage)

    created_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    tickets = [
        SimpleNamespace(
            id="ticket-1",
            subject="Order help from customer@example.com",
            status="open",
            priority="high",
            created_at=created_at,
            customer_name="Private Person",
            customer_email="customer@example.com",
        )
    ]
    messages = [
        SimpleNamespace(
            ticket_id="ticket-1",
            content="Email customer@example.com or call +1 (555) 123-4567",
            created_at=created_at,
        )
    ]

    class FakeQuery:
        def __init__(self, model):
            self.model = model
            self.limit_value = None

        def filter(self, *_args):
            return self

        def order_by(self, *_args):
            return self

        def limit(self, value):
            self.limit_value = value
            return self

        def all(self):
            return tickets if self.model is FakeTicket else messages

    class FakeDB:
        def __init__(self):
            self.queries = []

        def query(self, model):
            query = FakeQuery(model)
            self.queries.append(query)
            return query

    db = FakeDB()
    snapshot = crm_analyser_client.collect_tenant_tickets(db, "tenant-1")

    assert len(snapshot) == 1
    assert db.queries[0].limit_value == crm_analyser_client.ANALYSIS_TICKET_LIMIT
    assert db.queries[1].limit_value == crm_analyser_client.ANALYSIS_TICKET_LIMIT * 10
    assert len(db.queries) == 2
    assert snapshot[0]["requester"] == {"name": "", "email": ""}
    assert "customer@example.com" not in snapshot[0]["subject"]
    assert "customer@example.com" not in snapshot[0]["description"]
    assert "[redacted-email]" in snapshot[0]["description"]
    assert "[redacted-phone]" in snapshot[0]["description"]


@pytest.mark.asyncio
async def test_crm_analyser_snapshot_uses_valid_utc_timestamp(monkeypatch):
    import httpx
    from app.core import crm_analyser_client

    captured = {}

    class Response:
        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            return None

        def json(self):
            return self.body

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, json, headers=None):
            captured["snapshot"] = json["data"]
            return Response({"request_id": "req-test"})

        async def get(self, url, params, headers=None):
            return Response({"status": {"status": "completed", "result": {"work_order": {}}}})

    monkeypatch.setattr(crm_analyser_client, "get_crm_analyser_url", lambda: "https://analyser.example")
    monkeypatch.setenv("CRM_ANALYSER_API_KEY", "test-only")
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    await crm_analyser_client.analyze_crm_external(
        tickets=[{"subject": "Where is my order?"}],
        company_name="Example tenant",
        poll_interval=0,
        max_poll_attempts=1,
    )

    fetched_at = captured["snapshot"]["fetched_at"]
    assert fetched_at.endswith("Z")
    assert not fetched_at.endswith("+00:00Z")



def test_generic_custom_analyser_recommendation_is_routed_to_superglue_custom_provider():
    backend_root = Path(__file__).resolve().parents[2]
    source = (backend_root / "app/api/integrations.py").read_text(encoding="utf-8")
    assert 'raw_category in {"custom", "custom_integration"}' in source
    assert 'raw_name = "Custom integration"' in source
    assert 'raw_system_id = "custom"' in source
    assert '"custom_provider_required": generic_custom' in source
    assert '"superglue_available": bool(superglue_catalog.get("available"))' in source
