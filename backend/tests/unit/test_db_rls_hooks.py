"""Regression tests for transaction-local PostgreSQL RLS tenant binding."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, event

from app.core import db_rls


class FakeConnection:
    def __init__(self, transaction: object) -> None:
        self.transaction = transaction
        self.info: dict[str, object] = {}

    def get_transaction(self):
        return self.transaction


class FakeCursor:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def execute(self, statement: str, parameters: tuple[object, ...]) -> None:
        self.calls.append((statement, parameters))


def _run_hook(connection: FakeConnection, cursor: FakeCursor) -> None:
    db_rls._set_tenant_on_cursor(
        connection,
        cursor,
        "SELECT id FROM public.tickets",
        (),
        SimpleNamespace(),
        False,
    )


def test_sets_verified_tenant_once_per_transaction(monkeypatch) -> None:
    transaction = object()
    connection = FakeConnection(transaction)
    cursor = FakeCursor()
    monkeypatch.setattr(db_rls, "get_tenant_context", lambda: "company-a")
    monkeypatch.setattr(db_rls, "is_tenant_bypassed", lambda: False)

    _run_hook(connection, cursor)
    _run_hook(connection, cursor)

    assert len(cursor.calls) == 1
    assert cursor.calls[0][0] == (
        "SELECT set_config('app.current_tenant_id', %s, true)"
    )
    assert cursor.calls[0][1] == ("company-a",)
    assert connection.info[db_rls._RLS_TRANSACTION_STATE_KEY] == (
        transaction,
        "company-a",
    )


def test_empty_context_explicitly_clears_transaction_local_tenant(monkeypatch) -> None:
    connection = FakeConnection(object())
    cursor = FakeCursor()
    monkeypatch.setattr(db_rls, "get_tenant_context", lambda: None)
    monkeypatch.setattr(db_rls, "is_tenant_bypassed", lambda: False)

    _run_hook(connection, cursor)

    assert cursor.calls[0][1] == ("",)


def test_application_bypass_does_not_grant_database_bypass(monkeypatch) -> None:
    connection = FakeConnection(object())
    cursor = FakeCursor()
    monkeypatch.setattr(db_rls, "get_tenant_context", lambda: "company-a")
    monkeypatch.setattr(db_rls, "is_tenant_bypassed", lambda: True)

    _run_hook(connection, cursor)

    # A Python bypass only suppresses ORM company_id injection. It must not
    # silently grant RLS access when the DB login is NOBYPASSRLS.
    assert cursor.calls[0][1] == ("",)


def test_refuses_tenant_switch_inside_existing_transaction(monkeypatch) -> None:
    connection = FakeConnection(object())
    cursor = FakeCursor()
    tenant = {"value": "company-a"}
    monkeypatch.setattr(
        db_rls, "get_tenant_context", lambda: tenant["value"]
    )
    monkeypatch.setattr(db_rls, "is_tenant_bypassed", lambda: False)

    _run_hook(connection, cursor)
    tenant["value"] = "company-b"

    with pytest.raises(RuntimeError, match="Tenant context changed"):
        _run_hook(connection, cursor)

    assert len(cursor.calls) == 1


def test_new_transaction_can_bind_a_different_tenant(monkeypatch) -> None:
    connection = FakeConnection(object())
    cursor = FakeCursor()
    tenant = {"value": "company-a"}
    monkeypatch.setattr(
        db_rls, "get_tenant_context", lambda: tenant["value"]
    )
    monkeypatch.setattr(db_rls, "is_tenant_bypassed", lambda: False)

    _run_hook(connection, cursor)
    connection.transaction = object()
    tenant["value"] = "company-b"
    _run_hook(connection, cursor)

    assert [parameters for _, parameters in cursor.calls] == [
        ("company-a",),
        ("company-b",),
    ]


def test_fails_closed_without_an_active_transaction(monkeypatch) -> None:
    connection = FakeConnection(None)
    cursor = FakeCursor()
    monkeypatch.setattr(db_rls, "get_tenant_context", lambda: "company-a")
    monkeypatch.setattr(db_rls, "is_tenant_bypassed", lambda: False)

    with pytest.raises(RuntimeError, match="without an active transaction"):
        _run_hook(connection, cursor)

    assert cursor.calls == []


def test_postgresql_hook_is_not_registered_on_sqlite_engine() -> None:
    engine = create_engine("sqlite:///:memory:")
    try:
        db_rls.register_rls_hooks(engine)
        assert not event.contains(
            engine, "before_cursor_execute", db_rls._set_tenant_on_cursor
        )
    finally:
        engine.dispose()


def test_bootstrap_empty_context_can_become_tenant_scoped(monkeypatch) -> None:
    connection = FakeConnection(object())
    cursor = FakeCursor()
    tenant = {"value": None}
    monkeypatch.setattr(
        db_rls, "get_tenant_context", lambda: tenant["value"]
    )
    monkeypatch.setattr(db_rls, "is_tenant_bypassed", lambda: False)

    _run_hook(connection, cursor)
    tenant["value"] = "company-a"
    _run_hook(connection, cursor)

    assert [parameters for _, parameters in cursor.calls] == [
        ("",),
        ("company-a",),
    ]


def test_tenant_context_cannot_be_cleared_mid_transaction(monkeypatch) -> None:
    connection = FakeConnection(object())
    cursor = FakeCursor()
    tenant = {"value": "company-a"}
    monkeypatch.setattr(
        db_rls, "get_tenant_context", lambda: tenant["value"]
    )
    monkeypatch.setattr(db_rls, "is_tenant_bypassed", lambda: False)

    _run_hook(connection, cursor)
    tenant["value"] = None

    with pytest.raises(RuntimeError, match="Tenant context changed"):
        _run_hook(connection, cursor)

    assert len(cursor.calls) == 1
