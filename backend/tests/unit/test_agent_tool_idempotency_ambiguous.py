"""Node 5 must retain ambiguous writes and never replay them automatically."""

import pytest


@pytest.mark.asyncio
async def test_ambiguous_provider_result_is_retained_as_ambiguous_ledger_state(monkeypatch):
    from database import base
    from app.core import superglue_client
    from app.core.parwa_pipeline.nodes import node_5_act_verify

    updates = []

    class _Result:
        rowcount = 1

        def fetchone(self):
            return None

    class _DB:
        bind = None

        def execute(self, statement, params=None):
            if "update ticket_tool_executions" in str(statement).lower():
                updates.append(params)
            return _Result()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    calls = []

    async def ambiguous_tool(*_args, **_kwargs):
        calls.append("called")
        return {
            "success": False,
            "error": "provider response timed out; check provider state",
            "outcome_ambiguous": True,
        }

    monkeypatch.setattr(base, "SessionLocal", lambda: _DB())
    monkeypatch.setattr(superglue_client, "execute_tool", ambiguous_tool)
    monkeypatch.setattr(
        node_5_act_verify,
        "_run_action_safety_gate",
        lambda *args, **kwargs: {
            "blocked": False,
            "needs_approval": False,
            "safety_level": "write",
        },
    )

    result = await node_5_act_verify._execute_with_idempotency(
        "tenant_tool",
        {"ticket_id": "ticket-4"},
        "ticket-4:action",
        "ticket-4",
        "update_ticket",
        "tenant-1",
    )

    assert calls == ["called"]
    assert result["outcome_ambiguous"] is True
    assert updates[0]["status"] == "ambiguous"


@pytest.mark.asyncio
async def test_existing_ambiguous_ledger_entry_blocks_replay(monkeypatch):
    from database import base
    from app.core import superglue_client
    from app.core.parwa_pipeline.nodes import node_5_act_verify

    calls = []

    class _Existing:
        def fetchone(self):
            return ("ambiguous",)

    class _DB:
        bind = None

        def execute(self, _statement, _params=None):
            return _Existing()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    async def should_not_execute(*_args, **_kwargs):
        calls.append("executed")
        return {"success": True}

    monkeypatch.setattr(base, "SessionLocal", lambda: _DB())
    monkeypatch.setattr(superglue_client, "execute_tool", should_not_execute)
    monkeypatch.setattr(
        node_5_act_verify,
        "_run_action_safety_gate",
        lambda *args, **kwargs: {
            "blocked": False,
            "needs_approval": False,
            "safety_level": "write",
        },
    )

    result = await node_5_act_verify._execute_with_idempotency(
        "tenant_tool",
        {"ticket_id": "ticket-4"},
        "ticket-4:action",
        "ticket-4",
        "update_ticket",
        "tenant-1",
    )

    assert result["success"] is False
    assert "previous_attempt_ambiguous" in result["error"]
    assert calls == []
