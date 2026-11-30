"""Tenant isolation regression tests for webhook worker data access."""

from unittest.mock import MagicMock, call

import pytest

from app.services import webhook_service


def _mock_session(monkeypatch, record):
    db = MagicMock()
    query = db.query.return_value
    query.filter_by.return_value = query
    query.first.return_value = record
    monkeypatch.setattr(webhook_service, "SessionLocal", lambda: db)
    return db, query


def test_get_webhook_event_filters_by_company(monkeypatch):
    record = MagicMock(
        id="event-1",
        company_id="tenant-a",
        provider="shopify",
        event_id="provider-event-1",
        event_type="orders/updated",
        payload={},
        status="pending",
        processing_attempts=0,
        processing_started_at=None,
        completed_at=None,
        error_message=None,
        created_at=None,
        updated_at=None,
    )
    _db, query = _mock_session(monkeypatch, record)

    result = webhook_service.get_webhook_event("event-1", company_id="tenant-a")

    assert result["company_id"] == "tenant-a"
    assert query.filter_by.call_args_list == [
        call(id="event-1"),
        call(company_id="tenant-a"),
    ]


def test_get_webhook_event_does_not_return_another_tenants_event(monkeypatch):
    db, query = _mock_session(monkeypatch, None)

    with pytest.raises(ValueError, match="not found"):
        webhook_service.get_webhook_event("event-1", company_id="tenant-b")

    assert query.filter_by.call_args_list == [
        call(id="event-1"),
        call(company_id="tenant-b"),
    ]
    db.close.assert_called_once()


def test_mark_webhook_processed_filters_by_company(monkeypatch):
    record = MagicMock(
        id="event-1",
        status="pending",
        completed_at=None,
        processing_started_at=None,
        error_message=None,
    )
    db, query = _mock_session(monkeypatch, record)

    result = webhook_service.mark_webhook_processed(
        "event-1",
        status="processed",
        company_id="tenant-a",
    )

    assert result["status"] == "processed"
    assert query.filter_by.call_args_list == [
        call(id="event-1"),
        call(company_id="tenant-a"),
    ]
    db.commit.assert_called_once()
    db.close.assert_called_once()


def test_mark_webhook_processed_allows_intentionally_skipped_event(monkeypatch):
    record = MagicMock(
        id="event-1",
        status="pending",
        completed_at=None,
        processing_started_at=None,
        error_message=None,
    )
    db, query = _mock_session(monkeypatch, record)

    result = webhook_service.mark_webhook_processed(
        "event-1",
        status="skipped",
        company_id="tenant-a",
    )

    assert result["status"] == "skipped"
    assert query.filter_by.call_args_list == [
        call(id="event-1"),
        call(company_id="tenant-a"),
    ]
    db.commit.assert_called_once()
