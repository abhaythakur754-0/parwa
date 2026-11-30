"""Direct Stripe refunds reserve tenant idempotency before external writes."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


class _Result:
    def __init__(self, *, rowcount=0, record=None):
        self.rowcount = rowcount
        self.record = record

    def fetchone(self):
        return self.record


class _DB:
    bind = None

    def __init__(self, existing=None):
        self.existing = existing
        self.calls = []
        self.inserts = []
        self.updates = []
        self.commits = 0
        self.closed = False

    def execute(self, statement, params=None):
        sql = str(statement).lower()
        if "select status from ticket_tool_executions" in sql:
            self.calls.append("lookup")
            return _Result(record=self.existing)
        if "insert into ticket_tool_executions" in sql:
            self.calls.append("reserve")
            self.inserts.append(params)
            return _Result(rowcount=1)
        if "update ticket_tool_executions" in sql:
            self.calls.append("update")
            self.updates.append(params)
            return _Result(rowcount=1)
        raise AssertionError(f"Unexpected SQL in test: {sql}")

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.calls.append("rollback")

    def close(self):
        self.closed = True


class _Provider:
    def __init__(self, db, result):
        self.db = db
        self.result = result
        self.credentials = None
        self.kwargs = None

    def set_credentials(self, credentials):
        self.credentials = credentials

    async def create_refund(self, payment_intent_id, **kwargs):
        self.db.calls.append("provider")
        self.kwargs = {"payment_intent_id": payment_intent_id, **kwargs}
        return self.result


def _wire_refund(monkeypatch, db, provider_result):
    from database import base
    from app.services import integration_service
    from app.core.providers import payment_stripe

    provider = _Provider(db, provider_result)
    monkeypatch.setattr(base, "SessionLocal", lambda: db)
    monkeypatch.setattr(
        integration_service,
        "IntegrationService",
        lambda _db: SimpleNamespace(
            get_credential_config=lambda _tenant, _kind: {"api_key": "sk_test_unit"},
        ),
    )
    monkeypatch.setattr(payment_stripe, "StripeProvider", lambda: provider)
    return provider


@pytest.mark.asyncio
async def test_direct_refund_reserves_tenant_key_before_provider_write(monkeypatch):
    from app.core.parwa_pipeline.nodes import node_5_act_verify

    db = _DB()
    provider = _wire_refund(
        monkeypatch,
        db,
        SimpleNamespace(
            success=True,
            data={"refund": {"id": "re_test_1", "status": "succeeded"}},
            message="Refund created",
            outcome_ambiguous=False,
        ),
    )

    result = await node_5_act_verify._execute_real_refund(
        "tenant-a",
        {"amount": 12.50, "payment_intent_id": "pi_test_1"},
        {},
        ticket_id="ticket-1",
    )

    assert result["success"] is True
    assert result["refund_id"] == "re_test_1"
    assert db.calls.index("reserve") < db.calls.index("provider") < db.calls.index("update")
    assert db.inserts[0]["company_id"] == "tenant-a"
    assert db.inserts[0]["ticket_id"] == "ticket-1"
    assert provider.kwargs["idempotency_key"] == db.inserts[0]["key"]
    assert db.updates[0]["status"] == "completed"
    assert db.closed is True


@pytest.mark.asyncio
async def test_ambiguous_direct_refund_is_retained_and_reported(monkeypatch):
    from app.core.parwa_pipeline.nodes import node_5_act_verify

    db = _DB()
    _wire_refund(
        monkeypatch,
        db,
        SimpleNamespace(
            success=False,
            data=None,
            message="Stripe refund request timed out",
            outcome_ambiguous=True,
        ),
    )

    result = await node_5_act_verify._execute_real_refund(
        "tenant-a",
        {"amount": 12.50, "payment_intent_id": "pi_test_1"},
        {},
        ticket_id="ticket-1",
    )

    assert result["success"] is False
    assert result["outcome_ambiguous"] is True
    assert db.updates[0]["status"] == "ambiguous"


@pytest.mark.asyncio
async def test_existing_ambiguous_refund_blocks_provider_replay(monkeypatch):
    from app.core.parwa_pipeline.nodes import node_5_act_verify

    db = _DB(existing=("ambiguous",))
    provider = _wire_refund(
        monkeypatch,
        db,
        SimpleNamespace(success=True, data={"refund": {"id": "should-not-run"}}),
    )

    result = await node_5_act_verify._execute_real_refund(
        "tenant-a",
        {"amount": 12.50, "payment_intent_id": "pi_test_1"},
        {},
        ticket_id="ticket-1",
    )

    assert result["success"] is False
    assert result["outcome_ambiguous"] is True
    assert "manual_reconciliation" in result["error"]
    assert provider.kwargs is None
    assert "reserve" not in db.calls
    assert "provider" not in db.calls


@pytest.mark.asyncio
async def test_existing_completed_refund_is_reported_without_replay(monkeypatch):
    from app.core.parwa_pipeline.nodes import node_5_act_verify

    db = _DB(existing=("completed",))
    provider = _wire_refund(
        monkeypatch,
        db,
        SimpleNamespace(success=True, data={"refund": {"id": "should-not-run"}}),
    )

    result = await node_5_act_verify._execute_real_refund(
        "tenant-a",
        {"amount": 12.50, "payment_intent_id": "pi_test_1"},
        {},
        ticket_id="ticket-1",
    )

    assert result["success"] is True
    assert result["already_executed"] is True
    assert provider.kwargs is None


@pytest.mark.asyncio
async def test_stripe_adapter_sends_provider_idempotency_header(monkeypatch):
    from app.core.providers.payment_stripe import StripeProvider

    response = SimpleNamespace(
        status_code=200,
        json=lambda: {"id": "re_test_2"},
    )

    clients = []

    class _Client:
        def __init__(self, **_kwargs):
            self.post = AsyncMock(return_value=response)
            clients.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

    from app.core.providers import payment_stripe
    monkeypatch.setattr(payment_stripe.httpx, "AsyncClient", _Client)

    provider = StripeProvider()
    provider.set_credentials({"api_key": "sk_test_unit"})
    result = await provider.create_refund(
        "pi_test_2",
        amount=1250,
        idempotency_key="parwa-refund-test-key",
    )

    assert result.success is True
    assert clients[0].post.await_args.kwargs["headers"]["Idempotency-Key"] == "parwa-refund-test-key"
