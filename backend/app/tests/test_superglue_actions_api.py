"""
Unit tests for app/api/superglue_actions.py

Covers:
- POST /api/superglue/actions/classify — ephemeral classification
- GET /api/superglue/actions/ — list (no DB = empty)
- POST /api/superglue/actions/persist — persistence failures are not reported as success
- GET /api/superglue/actions/{tool_id} — get one (no DB = 404)
- PATCH /api/superglue/actions/{tool_id}/override — toggle (no DB = 404)

NOTE: We import the module via importlib to avoid the app.api.__init__.py chain
that requires sqlalchemy/database.

Run: pytest backend/app/tests/test_superglue_actions_api.py -v
"""

import sys
import os
import importlib

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace


# Import the router module directly, bypassing app.api.__init__
spec = importlib.util.spec_from_file_location(
    "superglue_actions",
    os.path.join(os.path.dirname(__file__), '..', 'api', 'superglue_actions.py'),
)
_sg_actions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(_sg_actions)
router = _sg_actions.router


def _make_client(db=None):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[_sg_actions.get_current_user] = lambda: SimpleNamespace(
        company_id="tenant-a"
    )
    app.dependency_overrides[_sg_actions.get_db] = lambda: db
    return TestClient(app)


class TestClassifyEndpoint:
    def test_classify_financial_tool(self):
        client = _make_client()
        resp = client.post("/api/superglue/actions/classify", json={
            "tool_name": "process_refund",
            "tool_description": "Refunds a customer",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["safety_level"] == "financial"
        assert data["needs_approval"] is True
        assert data["matched_keyword"] == "refund"
        assert data["confidence"] == 0.95
        assert "PCI-DSS" in data["regulatory_frameworks"]

    def test_classify_read_tool(self):
        client = _make_client()
        resp = client.post("/api/superglue/actions/classify", json={
            "tool_name": "get_order_status",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["safety_level"] == "read"
        assert data["needs_approval"] is False

    def test_classify_destructive_tool(self):
        client = _make_client()
        resp = client.post("/api/superglue/actions/classify", json={
            "tool_name": "delete_account",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["safety_level"] == "destructive"
        assert data["needs_approval"] is True
        assert "SOX" in data["regulatory_frameworks"]

    def test_classify_write_tool(self):
        client = _make_client()
        resp = client.post("/api/superglue/actions/classify", json={
            "tool_name": "update_address",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["safety_level"] == "write"
        assert data["needs_approval"] is False
        assert "SOC-2" in data["regulatory_frameworks"]

    def test_classify_missing_tool_name(self):
        client = _make_client()
        resp = client.post("/api/superglue/actions/classify", json={})
        assert resp.status_code == 422

    def test_classify_empty_tool_name(self):
        client = _make_client()
        resp = client.post("/api/superglue/actions/classify", json={
            "tool_name": "",
        })
        assert resp.status_code == 422


class TestListActionsEndpoint:
    def test_list_no_db(self):
        client = _make_client()
        resp = client.get("/api/superglue/actions/")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_list_with_safety_filter(self):
        client = _make_client()
        resp = client.get("/api/superglue/actions/?safety_level=financial")
        assert resp.status_code == 200


class TestGetActionEndpoint:
    def test_get_missing_tool(self):
        client = _make_client()
        resp = client.get("/api/superglue/actions/nonexistent-tool")
        assert resp.status_code == 404


class TestOverrideEndpoint:
    def test_override_missing_tool(self):
        client = _make_client()
        resp = client.patch("/api/superglue/actions/nonexistent-tool/override", json={
            "approval_required_override": True,
        })
        assert resp.status_code == 404


class TestPersistEndpoint:
    def test_persist_without_database_does_not_claim_success(self):
        client = _make_client()
        resp = client.post("/api/superglue/actions/persist", json={
            "tool_id": "refund-tool-1",
            "tool_name": "Process Refund",
            "tool_description": "Refunds a customer",
        })
        assert resp.status_code == 503
        assert resp.json()["detail"] == (
            "Database unavailable; safety classification was not persisted"
        )


class TestExecutionHistoryEndpoint:
    def test_execution_history_uses_durable_tenant_ledger_without_payloads(self):
        from types import SimpleNamespace
        from database.models.core import TicketToolExecution

        row = SimpleNamespace(
            idempotency_key="tenant-a:ticket-1:update-contact",
            ticket_id="ticket-1",
            tool_id="update-contact",
            action="update_contact",
            status="completed",
            error_message="token=must-not-be-returned",
            created_at=None,
            executed_at=None,
            input_data="must-not-be-returned",
        )

        class Query:
            def __init__(self):
                self.filters = []

            def filter(self, condition):
                self.filters.append(condition)
                return self

            def order_by(self, *_args):
                return self

            def limit(self, _limit):
                return self

            def all(self):
                return [row]

        class DB:
            def query(self, model):
                assert model is TicketToolExecution
                self.query_obj = Query()
                return self.query_obj

        db = DB()
        result = _sg_actions.list_tool_executions(
            limit=10, db=db, current_user=SimpleNamespace(company_id="tenant-a"),
        )

        assert result[0]["status"] == "completed"
        assert result[0]["idempotency_key"] == row.idempotency_key
        assert "input_data" not in result[0]
        assert "error_message" not in result[0]
        assert "must-not-be-returned" not in str(result)
        assert "ticket_tool_executions.company_id" in str(db.query_obj.filters[0])

class TestPersistedActionLookupAndOverride:
    def test_get_existing_action_is_tenant_scoped(self, monkeypatch):
        db = object()
        record = {
            "id": "row-1",
            "tool_id": "refund-tool",
            "tool_name": "Refund customer",
            "safety_level": "financial",
            "needs_approval": True,
            "regulatory_frameworks": ["PCI-DSS"],
            "is_active": True,
        }
        calls = []
        monkeypatch.setattr(
            _sg_actions,
            "get_classification",
            lambda company_id, tool_id, db_session=None: (
                calls.append((company_id, tool_id, db_session)) or record
            ),
        )

        response = _make_client(db=db).get("/api/superglue/actions/refund-tool")

        assert response.status_code == 200
        assert response.json()["tool_id"] == "refund-tool"
        assert calls == [("tenant-a", "refund-tool", db)]

    def test_override_existing_action_is_tenant_scoped(self, monkeypatch):
        db = object()
        record = {
            "id": "row-1",
            "tool_id": "refund-tool",
            "tool_name": "Refund customer",
            "safety_level": "financial",
            "needs_approval": True,
            "regulatory_frameworks": ["PCI-DSS"],
            "is_active": True,
        }
        calls = []
        monkeypatch.setattr(
            _sg_actions,
            "toggle_override",
            lambda company_id, tool_id, override, db_session=None: (
                calls.append((company_id, tool_id, override, db_session)) or record
            ),
        )

        response = _make_client(db=db).patch(
            "/api/superglue/actions/refund-tool/override",
            json={"approval_required_override": False},
        )

        assert response.status_code == 200
        assert response.json()["tool_id"] == "refund-tool"
        assert calls == [("tenant-a", "refund-tool", False, db)]


class TestExecutionReconciliationEndpoint:
    def test_reconcile_without_database_returns_503(self):
        client = _make_client()
        resp = client.post(
            "/api/superglue/actions/executions/reconcile",
            json={"idempotency_key": "tenant-a:t1:refund", "resolution": "completed"},
        )
        assert resp.status_code == 503

    def test_reconcile_ambiguous_execution_is_tenant_scoped(self):
        from database.models.core import SuperglueCallQueue, TicketToolExecution

        exec_row = SimpleNamespace(
            idempotency_key="tenant-a:t1:refund",
            company_id="tenant-a",
            ticket_id="t1",
            tool_id="refund",
            action="refund",
            status="ambiguous",
            error_message="Provider outcome unknown",
            executed_at=None,
        )
        queue_row = SimpleNamespace(
            idempotency_key="tenant-a:t1:refund",
            company_id="tenant-a",
            status="ambiguous",
            completed_at=None,
            error_message="Provider outcome unknown",
        )

        class Query:
            def __init__(self, rows):
                self._rows = rows
                self.filters = []

            def filter(self, *conditions):
                self.filters.extend(conditions)
                return self

            def first(self):
                return self._rows[0] if self._rows else None

            def all(self):
                return list(self._rows)

        class DB:
            def __init__(self):
                self.committed = False
                self.queries = {}

            def query(self, model):
                if model is TicketToolExecution:
                    q = Query([exec_row])
                elif model is SuperglueCallQueue:
                    q = Query([queue_row])
                else:
                    q = Query([])
                self.queries[model] = q
                return q

            def commit(self):
                self.committed = True

        db = DB()
        resp = _make_client(db=db).post(
            "/api/superglue/actions/executions/reconcile",
            json={
                "idempotency_key": "tenant-a:t1:refund",
                "resolution": "completed",
                "note": "Verified in Stripe dashboard",
            },
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "completed"
        assert data["executed_at"] is not None
        assert db.committed is True
        assert exec_row.status == "completed"
        assert exec_row.error_message == "Verified in Stripe dashboard"
        assert queue_row.status == "completed"
        assert any(
            "ticket_tool_executions.company_id" in str(c)
            for c in db.queries[TicketToolExecution].filters
        )

    def test_reconcile_rejects_non_ambiguous_execution(self):
        from database.models.core import TicketToolExecution

        exec_row = SimpleNamespace(
            idempotency_key="tenant-a:t1:refund",
            company_id="tenant-a",
            status="completed",
        )

        class Query:
            def filter(self, *_args):
                return self

            def first(self):
                return exec_row

        class DB:
            def query(self, model):
                assert model is TicketToolExecution
                return Query()

        resp = _make_client(db=DB()).post(
            "/api/superglue/actions/executions/reconcile",
            json={"idempotency_key": "tenant-a:t1:refund", "resolution": "failed"},
        )
        assert resp.status_code == 409

    def test_reconcile_missing_execution_returns_404(self):
        class Query:
            def filter(self, *_args):
                return self

            def first(self):
                return None

        class DB:
            def query(self, _model):
                return Query()

        resp = _make_client(db=DB()).post(
            "/api/superglue/actions/executions/reconcile",
            json={"idempotency_key": "tenant-b:t1:refund", "resolution": "failed"},
        )
        assert resp.status_code == 404


