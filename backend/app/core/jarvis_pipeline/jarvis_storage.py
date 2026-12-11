"""Restricted PostgreSQL connection shared by Jarvis and the escalation vault.

The login used by ``JARVIS_DATABASE_URL`` is a member of the NOLOGIN
``jarvis_storage_app`` role. Each operation assumes that role and sets a
transaction-local tenant value; PostgreSQL RLS remains the final row filter.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import threading
from contextlib import contextmanager
from typing import Iterator, Optional
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

_engine: Optional[Engine] = None
_engine_lock = threading.Lock()


def _derive_restricted_password(base_url: str, override_password: str = "") -> str:
    """Return the restricted login password using a stable domain-separated HMAC."""
    if override_password:
        return override_password
    parsed = urlsplit(base_url)
    master_password = unquote(parsed.password or "")
    if not master_password:
        return ""
    return hmac.new(
        master_password.encode("utf-8"),
        b"PARWA/JARVIS-DATABASE-LOGIN/V1",
        hashlib.sha256,
    ).hexdigest()


def _derive_restricted_url(base_url: str, password: str = "") -> str:
    """Derive a Session Pooler URL from the app's existing DATABASE_URL.

    Render already has the working Supabase database host in DATABASE_URL.
    For Supavisor, the app URL uses port 6543 (transaction mode); Jarvis uses
    the same hostname on 5432 (session mode) and a separate restricted login.
    This avoids duplicating the database host or reusing the privileged password.
    The login password is HMAC-derived from DATABASE_URL by default; an
    explicit JARVIS_DATABASE_PASSWORD can override it for isolated credentials.
    An explicit JARVIS_DATABASE_URL remains available for self-hosted setups.
    """
    if not base_url:
        return ""
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"postgresql", "postgresql+psycopg", "postgresql+psycopg2"}:
        return ""
    host = parsed.hostname or ""
    if not host:
        return ""

    original_user = unquote(parsed.username or "")
    password = _derive_restricted_password(base_url, password)
    if not password:
        return ""
    if host.endswith(".pooler.supabase.com"):
        # Supabase's pooler requires the project ref suffix on custom roles.
        if "." not in original_user:
            raise RuntimeError(
                "DATABASE_URL must use the Supabase pooler username format "
                "postgres.PROJECT_REF so the restricted role can be derived"
            )
        project_ref = original_user.split(".", 1)[1]
        username = f"jarvis_storage_login.{project_ref}"
        port = 5432  # Session mode; 6543 is transaction mode.
    else:
        # Private Docker PostgreSQL or Supabase direct connection.
        username = "jarvis_storage_login"
        port = 5432

    host_for_netloc = f"[{host}]" if ":" in host else host
    netloc = f"{quote(username, safe='.')}:{quote(password, safe='')}@{host_for_netloc}:{port}"
    query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
             if key.lower() != "sslmode"]
    if host not in {"db", "localhost", "127.0.0.1", "::1"}:
        query.append(("sslmode", "require"))
    return urlunsplit(("postgresql+psycopg", netloc, parsed.path or "/postgres", urlencode(query), ""))


def _get_config() -> tuple[str, bool]:
    try:
        from app.config import get_settings
        settings = get_settings()
        url = settings.JARVIS_DATABASE_URL or _derive_restricted_url(
            settings.DATABASE_URL, settings.JARVIS_DATABASE_PASSWORD or ""
        )
        return url, bool(settings.is_production)
    except Exception:
        url = os.environ.get("JARVIS_DATABASE_URL", "") or _derive_restricted_url(
            os.environ.get("DATABASE_URL", ""),
            os.environ.get("JARVIS_DATABASE_PASSWORD", ""),
        )
        return url, os.environ.get("ENVIRONMENT", "development").lower() == "production"


def sync_restricted_login_password() -> None:
    """Synchronize the NOLOGIN app user's password after admin DB credentials rotate.

    This uses the existing migration-capable DATABASE_URL only for the narrow
    ALTER ROLE operation. Jarvis queries themselves always connect as the
    restricted login and then SET ROLE to the NOLOGIN app role.
    """
    from app.config import get_settings

    settings = get_settings()
    explicit_url = settings.JARVIS_DATABASE_URL or ""
    if explicit_url:
        password = unquote(urlsplit(explicit_url).password or "")
    else:
        password = _derive_restricted_password(
            settings.DATABASE_URL, settings.JARVIS_DATABASE_PASSWORD or ""
        )
    if not password:
        raise RuntimeError(
            "Cannot provision jarvis_storage_login without a restricted password"
        )

    from database.base import _enforce_postgres_sslmode

    admin_engine = create_engine(
        _enforce_postgres_sslmode(settings.DATABASE_URL),
        pool_pre_ping=True,
        pool_size=1,
        max_overflow=0,
        connect_args={"connect_timeout": 10},
    )
    try:
        with admin_engine.begin() as connection:
            quoted = connection.execute(
                text("SELECT quote_literal(:password)"), {"password": password}
            ).scalar_one()
            connection.exec_driver_sql(
                f"ALTER ROLE jarvis_storage_login PASSWORD {quoted}"
            )
    finally:
        admin_engine.dispose()


def _secure_url(url: str) -> str:
    if not url.startswith(("postgresql://", "postgresql+")):
        raise RuntimeError("JARVIS_DATABASE_URL must use PostgreSQL")
    parsed = urlsplit(url)
    query = parse_qsl(parsed.query, keep_blank_values=True)
    modes = [value.lower() for key, value in query if key.lower() == "sslmode"]
    # Docker Compose's private service network is isolated from public traffic
    # and the bundled PostgreSQL service does not enable TLS by default. Permit
    # plaintext only for explicit local/private service hosts; all remote hosts
    # are forced to TLS regardless of a caller-supplied sslmode.
    private_host = (parsed.hostname or "").lower() in {
        "db", "localhost", "127.0.0.1", "::1"
    }
    if modes == ["disable"] and private_host:
        return urlunsplit(parsed._replace(query=urlencode(query)))
    if not modes or any(mode not in {"require", "verify-ca", "verify-full"} for mode in modes):
        query = [(key, value) for key, value in query if key.lower() != "sslmode"]
        query.append(("sslmode", "require"))
    return urlunsplit(parsed._replace(query=urlencode(query)))


def get_engine() -> Engine:
    """Return the private, pooled engine; fail closed in production."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                url, production = _get_config()
                if not url:
                    if production:
                        raise RuntimeError(
                            "JARVIS_DATABASE_URL is required in production; "
                            "refusing non-durable Jarvis storage."
                        )
                    raise RuntimeError("JARVIS_DATABASE_URL is not configured")
                _engine = create_engine(
                    _secure_url(url),
                    pool_pre_ping=True,
                    pool_size=3,
                    max_overflow=2,
                    pool_recycle=1800,
                    connect_args={"connect_timeout": 10},
                )
    return _engine


def validate_tenant_id(tenant_id: Optional[str]) -> str:
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise RuntimeError("A verified tenant context is required for Jarvis storage")
    value = tenant_id.strip()
    if (
        len(value) > 255
        or any(ord(ch) < 32 for ch in value)
        or any(ch in value for ch in "&=#?%+")
    ):
        raise ValueError("Invalid tenant identifier")
    return value


@contextmanager
def tenant_connection(tenant_id: Optional[str]) -> Iterator[Connection]:
    """Open one transaction under the restricted storage role and tenant."""
    tenant = validate_tenant_id(tenant_id)
    engine = get_engine()
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.exec_driver_sql("SET LOCAL ROLE jarvis_storage_app")
            connection.execute(
                text("SELECT set_config('parwa.tenant_id', :tenant_id, true)"),
                {"tenant_id": tenant},
            )
            yield connection
            transaction.commit()
        except Exception:
            transaction.rollback()
            raise


@contextmanager
def restricted_connection() -> Iterator[Connection]:
    """Open a restricted connection for connection-only health checks."""
    engine = get_engine()
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.exec_driver_sql("SET LOCAL ROLE jarvis_storage_app")
            yield connection
            transaction.commit()
        except Exception:
            transaction.rollback()
            raise


def current_tenant_id() -> Optional[str]:
    try:
        from app.core.tenant_context import get_tenant_context
        return get_tenant_context()
    except Exception:
        return None


def reset_engine() -> None:
    """Dispose the cached engine (tests and controlled credential rotation)."""
    global _engine
    with _engine_lock:
        if _engine is not None:
            _engine.dispose()
            _engine = None
