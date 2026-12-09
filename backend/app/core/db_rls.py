"""
CROSS-17: Bind PostgreSQL row-level-security context to each transaction.

The SQLAlchemy connection hook copies the verified tenant identity from
``app.core.tenant_context`` into PostgreSQL's transaction-local
``app.current_tenant_id`` setting. It runs once, on the first statement in a
transaction, and pins that transaction to one tenant identity.

A missing tenant or an explicit application-level ``tenant_bypass`` produces
an empty database tenant setting. The bypass flag is NOT a database security
bypass: a NOBYPASSRLS login will see no tenant rows in that state. Global
administrative work must use a separately authorized privileged connection.

The transaction-local setting is reset automatically on commit/rollback.
Changing tenant identity during an open transaction is rejected to prevent a
single Session/connection from being reused across tenants.
"""

import logging
import threading
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy import event
from sqlalchemy.engine import Engine

logger = logging.getLogger("parwa.rls")

# ── Thread-local storage for current tenant ID ────────────────────
# Kept as a thin standalone cache so this module can work even if
# app.core.tenant_context is not importable (e.g. in standalone scripts).
_tenant_context = threading.local()


def set_tenant_context(company_id: str) -> None:
    """Set the current tenant ID for this thread.

    In the main application, prefer ``app.core.tenant_context.set_tenant_context``
    which updates both ContextVar and threading.local simultaneously.
    This function is provided for standalone / test usage.
    """
    _tenant_context.company_id = company_id


def get_tenant_context() -> Optional[str]:
    """Get the current tenant ID for this thread.

    First tries ``app.core.tenant_context`` (async ContextVar-aware),
    then falls back to the local threading.local cache.
    """
    # Try the full tenant_context module first (handles both async + sync)
    try:
        from app.core.tenant_context import get_tenant_context as _gtx

        value = _gtx()
        if value is not None:
            return value
    except ImportError:
        pass
    # Fall back to local threading.local
    return getattr(_tenant_context, "company_id", None)


def clear_tenant_context() -> None:
    """Clear the current tenant context."""
    try:
        from app.core.tenant_context import clear_tenant_context as _ctx

        _ctx()
    except ImportError:
        pass
    try:
        delattr(_tenant_context, "company_id")
    except AttributeError:
        pass


def is_tenant_bypassed() -> bool:
    """Check if tenant bypass is currently active."""
    try:
        from app.core.tenant_context import is_tenant_bypassed as _ib

        return _ib()
    except ImportError:
        return False


@contextmanager
def tenant_scope(company_id: str) -> Generator[None, None, None]:
    """Context manager for tenant-scoped database operations.

    Sets the tenant context so that the SQLAlchemy RLS hook binds
    ``app.current_tenant_id`` once for each transaction.

    Example::

        with tenant_scope("comp-abc-123"):
            users = db.execute(select(User)).scalars().all()
            # Only users from comp-abc-123 are returned
    """
    set_tenant_context(company_id)
    try:
        yield
    finally:
        clear_tenant_context()


# ═══════════════════════════════════════════════════════════════════
# SQLAlchemy event hook
# ═══════════════════════════════════════════════════════════════════

_RLS_TRANSACTION_STATE_KEY = "_parwa_rls_transaction_tenant"


def _current_database_tenant_id() -> str:
    """Return the tenant identity to pin for the next DB transaction.

    No context and explicit tenant bypass both map to an empty value. This is
    deliberately fail-closed for NOBYPASSRLS connections; Python-level bypass
    must never be interpreted as a PostgreSQL privilege escalation.
    """
    if is_tenant_bypassed():
        return ""

    company_id = get_tenant_context()
    if not isinstance(company_id, str):
        return ""

    normalized = company_id.strip()
    return normalized if normalized else ""


def _set_tenant_on_cursor(
    conn,
    cursor,
    statement: str,
    parameters,
    context,
    executemany: bool,
) -> None:
    """Set RLS context once per transaction and reject identity changes."""
    transaction = conn.get_transaction()
    if transaction is None:
        # SQLAlchemy normally autobegins before this event fires. Refuse to
        # execute a statement without a transaction-local RLS context rather
        # than silently issuing an unscoped query if that contract changes.
        raise RuntimeError(
            "PostgreSQL statement started without an active transaction; "
            "refusing to execute without an RLS tenant context"
        )

    tenant_id = _current_database_tenant_id()
    previous = conn.info.get(_RLS_TRANSACTION_STATE_KEY)

    if previous is not None and previous[0] is transaction:
        previous_tenant_id = previous[1]
        if previous_tenant_id == tenant_id:
            return
        if previous_tenant_id:
            raise RuntimeError(
                "Tenant context changed during an active PostgreSQL transaction; "
                "close the transaction before switching tenants"
            )
        # A transaction may perform an unauthenticated/bootstrap lookup before
        # the tenant is resolved. Empty -> tenant is safe: the earlier RLS
        # queries were fail-closed. A non-empty tenant is never switched or
        # cleared until the root transaction ends.
        if tenant_id:
            cursor.execute(
                "SELECT set_config('app.current_tenant_id', %s, true)",
                (tenant_id,),
            )
            conn.info[_RLS_TRANSACTION_STATE_KEY] = (transaction, tenant_id)
        return

    # Always set the value, including an empty value for unauthenticated or
    # privileged application-level work. SET LOCAL prevents connection-pool
    # reuse from carrying tenant context into the next transaction.
    cursor.execute(
        "SELECT set_config('app.current_tenant_id', %s, true)",
        (tenant_id,),
    )
    conn.info[_RLS_TRANSACTION_STATE_KEY] = (transaction, tenant_id)


def register_rls_hooks(engine: Engine) -> None:
    """Register one transaction-pinned RLS hook on a SQLAlchemy engine.

    The hook runs on the first SQL statement of each root transaction. It
    uses the DBAPI cursor directly to avoid recursively invoking SQLAlchemy's
    ``before_cursor_execute`` event while setting the transaction-local GUC.
    Subsequent statements in the same transaction reuse the pinned tenant
    identity; a tenant change raises instead of silently switching scope.
    """
    if engine.dialect.name != "postgresql":
        logger.debug(
            "rls_hooks_not_registered_for_non_postgresql_engine",
            extra={"dialect": engine.dialect.name},
        )
        return

    if event.contains(engine, "before_cursor_execute", _set_tenant_on_cursor):
        return

    event.listen(engine, "before_cursor_execute", _set_tenant_on_cursor)
    logger.info(
        "rls_hooks_registered",
        extra={"binding": "transaction_local", "tenant_context": "pinned"},
    )
