"""Tenant isolation and regression unit tests for CRM webhooks, resolution lookup, stored analysis, and webhook event log."""

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request


def _make_request(path: str = "/api/crm/webhooks/generic", query: str = "") -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": path,
        "query_string": query.encode("utf-8"),
        "headers": [],
    }
    return Request(scope)


def test_crm_webhook_tenant_fails_closed_in_production(monkeypatch):
    from app.api import crm_webhooks

    monkeypatch.setattr(
        crm_webhooks,
        "get_settings",
        lambda: SimpleNamespace(is_production=True),
    )

    with pytest.raises(HTTPException) as exc_info:
        crm_webhooks._resolve_crm_webhook_tenant(
            _make_request(),
            "generic",
            {"ticket_id": "CRM-101", "message": "Help"},
            {"ticket_id": "CRM-101"},
        )

    assert exc_info.value.status_code == 400
    assert "company_id" in exc_info.value.detail


def test_crm_webhook_tenant_accepts_query_or_payload_company_id(monkeypatch):
    from app.api import crm_webhooks

    monkeypatch.setattr(
        crm_webhooks,
        "get_settings",
        lambda: SimpleNamespace(is_production=True),
    )

    from_query = crm_webhooks._resolve_crm_webhook_tenant(
        _make_request(query="company_id=tenant-alpha"),
        "zendesk",
        {"ticket_id": "CRM-101"},
        {"ticket_id": "CRM-101"},
    )
    from_payload = crm_webhooks._resolve_crm_webhook_tenant(
        _make_request(),
        "generic",
        {"ticket_id": "CRM-101", "company_id": "tenant-beta"},
        {"ticket_id": "CRM-101"},
    )

    assert from_query == "tenant-alpha"
    assert from_payload == "tenant-beta"


def test_crm_webhook_tenant_preserves_sandbox_fallback_outside_production(monkeypatch):
    from app.api import crm_webhooks

    monkeypatch.setattr(
        crm_webhooks,
        "get_settings",
        lambda: SimpleNamespace(is_production=False),
    )

    tenant = crm_webhooks._resolve_crm_webhook_tenant(
        _make_request(),
        "generic",
        {"ticket_id": "CRM-101"},
        {"ticket_id": "CRM-101"},
    )
    assert tenant == "tenant_001"


def test_build_crm_parwa_ticket_id_is_tenant_scoped_and_within_column_limit():
    from app.api.crm_webhooks import _build_crm_parwa_ticket_id

    id_a = _build_crm_parwa_ticket_id("tenant-a", "101")
    id_b = _build_crm_parwa_ticket_id("tenant-b", "101")
    long_id = _build_crm_parwa_ticket_id("tenant-a", "very-long-external-crm-ticket-identifier-999999")

    assert id_a != id_b
    assert len(id_a) <= 36
    assert len(id_b) <= 36
    assert len(long_id) <= 36


def test_find_ticket_by_crm_id_filters_by_company_id(monkeypatch):
    import sqlalchemy
    from database.models import tickets as ticket_models
    from app.services.crm_resolution_service import CRMResolutionService

    monkeypatch.setattr(sqlalchemy, "or_", lambda *args: args[0])

    class _FakeCol:
        def __init__(self, name):
            self.name = name

        def __eq__(self, other):
            return f"{self.name} == {other}"

        def contains(self, val):
            return f"{self.name}.contains({val})"

        def like(self, val):
            return f"{self.name}.like({val})"

        def desc(self):
            return self

    class _FakeTicket:
        company_id = _FakeCol("tickets.company_id")
        metadata_json = _FakeCol("tickets.metadata_json")
        created_at = _FakeCol("tickets.created_at")

    monkeypatch.setattr(ticket_models, "Ticket", _FakeTicket)

    db = MagicMock()
    query = db.query.return_value
    query.filter.return_value = query
    query.order_by.return_value = query
    query.first.return_value = None

    CRMResolutionService.find_ticket_by_crm_id(db, "CRM-101", company_id="tenant-a")

    assert query.filter.call_count == 2
    tenant_filter = str(query.filter.call_args_list[1][0][0])
    assert "tickets.company_id" in tenant_filter


def test_analyze_stored_delegates_to_crm_analyzer_service(monkeypatch):
    from app.api import integrations
    from app.services import crm_analyzer_service

    expected = {
        "analysis_id": "analysis-1",
        "company_id": "tenant-a",
        "analyzed_at": "2026-11-30T00:00:00+00:00",
        "connected_integrations": [],
        "data_profile": {"crm_analyser_completed": True},
        "detected_gaps": [],
        "recommendations": [],
        "analysis_summary": "All good",
        "is_actioned": False,
        "actioned_at": None,
        "llm_model_used": "",
        "llm_tokens_used": 0,
        "is_stored": True,
    }
    captured = {}

    class StubService:
        def __init__(self, db):
            captured["db"] = db

        def get_stored_analysis(self, company_id):
            captured["company_id"] = company_id
            return expected

    monkeypatch.setattr(crm_analyzer_service, "CRMAnalyzerService", StubService)
    sentinel_db = MagicMock()
    sentinel_db.query.return_value.filter.return_value.all.return_value = []
    result = asyncio.run(
        integrations.api_get_stored_analysis(
            user=SimpleNamespace(company_id="tenant-a"),
            db=sentinel_db,
        )
    )

    assert captured == {"db": sentinel_db, "company_id": "tenant-a"}
    assert result["success"] is True
    assert result["analysis_id"] == "analysis-1"


def test_analyze_stored_rejects_legacy_incomplete_analysis(monkeypatch):
    from app.api import integrations
    from app.services import crm_analyzer_service

    incomplete = {
        "analysis_id": "legacy-analysis",
        "company_id": "tenant-a",
        "data_profile": {},
        "recommendations": [],
        "is_stored": True,
    }

    class StubService:
        def __init__(self, db):
            pass

        def get_stored_analysis(self, company_id):
            assert company_id == "tenant-a"
            return incomplete

    monkeypatch.setattr(crm_analyzer_service, "CRMAnalyzerService", StubService)
    result = asyncio.run(
        integrations.api_get_stored_analysis(
            user=SimpleNamespace(company_id="tenant-a"),
            db=MagicMock(),
        )
    )

    assert result["success"] is False
    assert "incomplete" in result["message"].lower()


def test_list_webhook_events_filters_by_user_company_id(monkeypatch):
    from app.api import webhooks
    from database import base
    from database.models import webhook_event as webhook_event_models

    class _FakeCol:
        def __init__(self, name):
            self.name = name

        def __eq__(self, other):
            return f"{self.name} == {other}"

        def desc(self):
            return self

    class _FakeWebhookEvent:
        company_id = _FakeCol("webhook_events.company_id")
        created_at = _FakeCol("webhook_events.created_at")

    monkeypatch.setattr(webhook_event_models, "WebhookEvent", _FakeWebhookEvent)

    db = MagicMock()
    query = db.query.return_value
    query.filter.return_value = query
    query.order_by.return_value = query
    query.limit.return_value = query
    query.all.return_value = []

    class Ctx:
        def __enter__(self):
            return db

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(base, "get_db_context", lambda: Ctx())

    result = asyncio.run(
        webhooks.list_webhook_events(
            limit=25,
            user=SimpleNamespace(company_id="tenant-a", is_platform_admin=True),
        )
    )

    assert result == {"events": []}
    assert query.filter.call_count == 1
    assert "webhook_events.company_id" in str(query.filter.call_args_list[0][0][0])
