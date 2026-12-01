"""
PARWA Redis Connection Layer (BC-001)

Provides a managed Redis connection pool with tenant-scoped key namespacing.
Every Redis key MUST include company_id in the namespace: parwa:{company_id}:*

BC-001: No global keys — all keys are tenant-isolated.
BC-011: Redis URL loaded from environment, never hardcoded.
BC-012: Development may use fakeredis; production requires real Redis and fails closed.

Day 20: Added key validation enforcement:
- validate_tenant_key() checks key follows parwa:{company_id}:* pattern
- validate_tenant_keys() filters to only keys matching current tenant
- safe_get() / safe_mget() validate tenant key prefix before operating
- Warning logged for raw key access attempts

Phase 6: Redis Key Namespace Manager integration:
- build_key() / get_ttl() imported from redis_key_manager
- namespaced_set() / namespaced_get() use key manager for auto-TTL
- run_startup_audit() logs orphaned keys and missing TTLs

Usage:
    from app.core.redis import get_redis, make_key

    redis = get_redis()
    await redis.set(make_key("session", company_id, session_id), "data")
    value = await redis.get(make_key("session", company_id, session_id))

    # Phase 6: New namespaced operations (auto-TTL)
    from app.core.redis import namespaced_set, namespaced_get
    from app.core.redis_key_manager import RedisNamespace

    await namespaced_set(RedisNamespace.CACHE, "acme", "key", {"data": 1})
    result = await namespaced_get(RedisNamespace.CACHE, "acme", "key")
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from typing import Any, List, Optional

import redis.asyncio as aioredis

from app.config import get_settings
from app.logger import get_logger
from app.core.redis_key_manager import RedisNamespace
from app.core.redis_url_safety import require_redis_tls_verification, safe_redis_target

logger = get_logger("redis")

# Module-level redis client singleton
_redis_client: Optional[aioredis.Redis] = None
_redis_error_logged: bool = False  # Only log Redis errors once

# H1 fix: Thread-safety for sync contexts.
# _redis_init_lock protects the async path (get_redis).
# _redis_thread_lock is available for any future sync get_redis_sync() function
# or background thread that accesses _redis_client.  Currently there is no
# sync accessor, so this lock is a defensive placeholder.
_redis_thread_lock = threading.Lock()
_redis_init_lock = asyncio.Lock()

# NOTE: No sync get_redis() or get_redis_sync() exists in this module.
# If one is added in the future, it MUST acquire _redis_thread_lock
# before reading/writing _redis_client to prevent cross-thread races.

# Key namespace prefix — BC-001: all keys scoped by tenant
NAMESPACE_PREFIX = "parwa"

# Pattern for validating tenant-scoped keys: parwa:{company_id}:*
_TENANT_KEY_PATTERN = re.compile(r"^parwa:[^:]+:.+$")

# Pattern for raw (non-tenant) keys that should trigger warnings
_RAW_KEY_PATTERN = re.compile(r"^(?!parwa:)")


def make_key(company_id: str, *parts: str) -> str:
    """Build a tenant-scoped Redis key.

    Every key follows the format: parwa:{company_id}:{part1}:{part2}:...

    BC-001: company_id is ALWAYS the first segment after the prefix.
    This prevents any possibility of cross-tenant key collision.

    Args:
        company_id: The tenant identifier (required, no default).
        *parts: Additional key segments (e.g., "session", "abc123").

    Returns:
        Namespaced Redis key string.

    Raises:
        ValueError: If company_id is empty or contains control characters.

    Examples:
        >>> make_key("acme", "session", "sess_123")
        'parwa:acme:session:sess_123'
        >>> make_key("acme", "rate_limit")
        'parwa:acme:rate_limit'
    """
    if not company_id or not isinstance(company_id, str):
        raise ValueError(
            "company_id is required and must be a non-empty string (BC-001)"
        )
    if not company_id.strip():
        raise ValueError("company_id must not be whitespace-only (BC-001)")
    # Reject control characters (same guard as tenant middleware)
    if any(ord(c) < 32 for c in company_id):
        raise ValueError("Invalid company_id: contains control characters")
    # Sanitize: strip whitespace
    company_id = company_id.strip()
    # Build the namespaced key
    segments = [NAMESPACE_PREFIX, company_id] + list(parts)
    return ":".join(segments)


def validate_tenant_key(key: str) -> bool:
    """Check if a Redis key follows the tenant-scoped pattern.

    Valid keys must match: parwa:{company_id}:*

    Args:
        key: The Redis key to validate.

    Returns:
        True if the key is properly tenant-scoped, False otherwise.
    """
    if not key or not isinstance(key, str):
        return False
    return bool(_TENANT_KEY_PATTERN.match(key))


def validate_tenant_keys(keys: list) -> list:
    """Filter a list of keys to only include those matching the current tenant.

    Reads the current company_id from tenant_context and filters keys
    to only those starting with parwa:{company_id}:.

    Keys that don't match the pattern are logged as potential cross-tenant
    access attempts.

    Args:
        keys: List of Redis key strings.

    Returns:
        Filtered list containing only keys matching the current tenant.
    """
    from app.core.tenant_context import get_tenant_context

    company_id = get_tenant_context()
    if not company_id:
        logger.warning(
            "validate_tenant_keys_no_context",
            extra={"key_count": len(keys)},
        )
        # Without context, can't validate — return empty for safety
        return []

    prefix = f"parwa:{company_id}:"
    valid_keys = []
    rejected_keys = []

    for key in keys:
        if isinstance(key, str) and key.startswith(prefix):
            valid_keys.append(key)
        else:
            rejected_keys.append(key)

    if rejected_keys:
        logger.warning(
            "tenant_key_rejection",
            extra={
                "company_id": company_id,
                "rejected_count": len(rejected_keys),
                "rejected_keys_sample": rejected_keys[:5],
            },
        )

    return valid_keys


async def safe_get(key: str, default: Any = None) -> Any:
    """Safely get a Redis key with tenant validation.

    Validates that the key follows the parwa:{company_id}:* pattern
    before performing the operation. Keys that don't match are rejected
    with a warning log.

    Args:
        key: The Redis key to retrieve.
        default: Value to return if key is invalid or not found.

    Returns:
        The cached value, default, or None.
    """
    if not validate_tenant_key(key):
        logger.warning(
            "safe_get_rejected_non_tenant_key",
            extra={"key": key[:100]},
        )
        return default

    try:
        client = await get_redis()
        value = await client.get(key)
        if value is not None:
            try:
                return json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return value
        return default
    except Exception:
        return default


async def safe_set(key: str, value: Any, ttl_seconds: int = 300) -> bool:
    """Safely set a Redis key with tenant validation and TTL.

    Mirror of safe_get(): validates the key follows the
    parwa:{company_id}:* pattern before operating, and fails open
    (returns False instead of raising) so cache writes can never break
    a request (BC-012).

    Args:
        key: The tenant-scoped key to write.
        value: Value to store (JSON-serialized if not a string).
        ttl_seconds: Time-to-live in seconds (default 5 minutes).

    Returns:
        True if the write succeeded, False otherwise (fail-open).
    """
    if not validate_tenant_key(key):
        logger.warning(
            "safe_set_rejected_non_tenant_key",
            extra={"key": key[:100]},
        )
        return False

    try:
        client = await get_redis()
        serialized = value if isinstance(value, str) else json.dumps(value)
        await client.set(key, serialized, ex=ttl_seconds)
        return True
    except Exception:
        return False


async def safe_mget(keys: List[str]) -> List[Any]:
    """Safely get multiple Redis keys with tenant validation.

    Filters keys through validate_tenant_keys() to ensure only
    keys belonging to the current tenant are accessed.

    Args:
        keys: List of Redis keys to retrieve.

    Returns:
        List of values (None for missing/invalid keys).
    """
    valid_keys = validate_tenant_keys(keys)

    if not valid_keys:
        return [None] * len(keys)

    try:
        client = await get_redis()
        # Get values only for valid keys
        valid_values = await client.mget(valid_keys)
        # Build result: valid key → value, invalid key → None
        valid_set = set(valid_keys)
        result = []
        valid_idx = 0
        for key in keys:
            if key in valid_set:
                val = valid_values[valid_idx]
                if val is not None:
                    try:
                        result.append(json.loads(val))
                    except (json.JSONDecodeError, TypeError):
                        result.append(val)
                else:
                    result.append(None)
                valid_idx += 1
            else:
                result.append(None)
        return result
    except Exception:
        return [None] * len(keys)


def _log_raw_key_access(key: str, operation: str) -> None:
    """Log a warning when a raw (non-tenant-scoped) key is accessed.

    Args:
        key: The raw key being accessed.
        operation: The operation being performed (e.g., 'get', 'set').
    """
    logger.warning(
        "raw_key_access_attempt",
        extra={
            "key": key[:100],
            "operation": operation,
            "warning": (
                "Redis key does not follow tenant-scoped pattern "
                "parwa:{company_id}:*. Use make_key() or safe_* wrappers."
            ),
        },
    )


async def get_redis() -> aioredis.Redis:
    """Get or create the Redis connection pool singleton.

    Uses connection pooling for efficient connection reuse.
    Redis URL is loaded from REDIS_URL environment variable (BC-011).
    Uses fakeredis only in non-production environments; production never substitutes in-memory state.

    Returns:
        Async Redis client connected to the pool.

    Raises:
        RuntimeError: If REDIS_URL is not configured (empty).
        Exception: If Redis is unreachable (callers should handle
                   with fail-open per BC-012).
    """
    global _redis_client  # noqa: PLW0603
    if _redis_client is None:
        async with _redis_init_lock:
            if _redis_client is None:  # double-check pattern
                settings = get_settings()
                if not settings.REDIS_URL:
                    raise RuntimeError(
                        "REDIS_URL is not configured. "
                        "Redis is required for caching/rate-limiting. "
                        "Set REDIS_URL in .env or run with Redis."
                    )

                # Try real Redis first, fall back to fakeredis (BC-012)
                try:
                    # Build connection kwargs
                    conn_kwargs = dict(
                        encoding="utf-8",
                        decode_responses=True,
                        max_connections=20,
                        socket_timeout=5,
                        socket_connect_timeout=5,
                        retry_on_timeout=True,
                        health_check_interval=30,
                    )
                    # Keep TLS for rediss:// and validate the server certificate.
                    # REDIS_URL may already contain credentials (e.g. Upstash).
                    # If a separate REDIS_PASSWORD is supplied, pass it to the
                    # actual connection client rather than merely validating it.
                    if settings.REDIS_PASSWORD:
                        conn_kwargs["password"] = settings.REDIS_PASSWORD
                    redis_url = require_redis_tls_verification(settings.REDIS_URL)
                    client = aioredis.from_url(
                        redis_url,
                        **conn_kwargs,
                    )
                    # Test connection
                    await asyncio.wait_for(client.ping(), timeout=3)
                    _redis_client = client
                    logger.info(
                        "redis_connected target=%s",
                        safe_redis_target(redis_url),
                    )
                except Exception as conn_err:
                    # An in-memory fallback silently loses sessions, locks,
                    # rate limits, and revocation state across processes/restarts.
                    # It must never be used in production.
                    global _redis_error_logged
                    if settings.is_production:
                        logger.error(
                            "redis_connection_failed_in_production; refusing in-memory fallback error=%s",
                            str(conn_err)[:200],
                        )
                        raise RuntimeError(
                            "Redis is unavailable in production; refusing to start with an in-memory substitute."
                        ) from conn_err

                    if not _redis_error_logged:
                        logger.warning(
                            "redis_fallback_to_fakeredis (development only; will not log again) error=%s",
                            str(conn_err)[:200])
                        _redis_error_logged = True
                    try:
                        import fakeredis.aioredis
                        _redis_client = fakeredis.aioredis.FakeRedis(
                            decode_responses=True
                        )
                        logger.info("redis_fakeredis_connected")
                    except ImportError:
                        logger.error("redis_fakeredis_not_available")
                        raise conn_err
    return _redis_client


async def close_redis() -> None:
    """Close the Redis connection pool gracefully.

    Must be called during application shutdown to prevent connection leaks.
    Safe to call multiple times (idempotent).
    """
    global _redis_client  # noqa: PLW0603
    if _redis_client is not None:
        try:
            await _redis_client.aclose()
            logger.info("redis_disconnected")
        except Exception as exc:
            logger.warning("redis_disconnect_error error=%s", str(exc))
        finally:
            _redis_client = None


async def redis_health_check() -> dict:
    """Check Redis connectivity and return health status.

    Used by the /health endpoint (BC-012) to detect Redis failures.

    Returns:
        Dict with 'status' ('healthy' or 'unhealthy'), 'latency_ms',
        and optional 'error'.
    """
    start = time.monotonic()
    try:
        client = await get_redis()
        await client.ping()
        latency = round((time.monotonic() - start) * 1000, 2)
        return {"status": "healthy", "latency_ms": latency}
    except Exception as exc:
        latency = round((time.monotonic() - start) * 1000, 2)
        logger.warning("redis_health_check_failed error=%s", str(exc))
        return {
            "status": "unhealthy",
            "latency_ms": latency,
            "error": str(exc),
        }


async def cache_get(
    company_id: str, key: str, default: Any = None
) -> Any:
    """Get a cached value by tenant-scoped key.

    Args:
        company_id: Tenant identifier (BC-001).
        key: Cache key suffix (appended after company_id).
        default: Value to return if key not found.

    Returns:
        Cached value or default.
    """
    try:
        client = await get_redis()
        value = await client.get(make_key(company_id, "cache", key))
        if value is not None:
            try:
                return json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return value
        return default
    except Exception:
        return default


async def cache_set(
    company_id: str,
    key: str,
    value: Any,
    ttl_seconds: int = 300,
) -> bool:
    """Set a cached value with tenant-scoped key and TTL.

    Args:
        company_id: Tenant identifier (BC-001).
        key: Cache key suffix.
        value: Value to cache (will be JSON-serialized if not string).
        ttl_seconds: Time-to-live in seconds (default 5 minutes).

    Returns:
        True if set succeeded, False otherwise.
    """
    try:
        client = await get_redis()
        serialized = value if isinstance(value, str) else json.dumps(value)
        await client.set(
            make_key(company_id, "cache", key),
            serialized,
            ex=ttl_seconds,
        )
        return True
    except Exception:
        return False


async def cache_delete(company_id: str, key: str) -> bool:
    """Delete a cached value by tenant-scoped key.

    Args:
        company_id: Tenant identifier (BC-001).
        key: Cache key suffix to delete.

    Returns:
        True if delete succeeded, False otherwise.
    """
    try:
        client = await get_redis()
        await client.delete(make_key(company_id, "cache", key))
        return True
    except Exception:
        return False


# ═══════════════════════════════════════════════════════════════════════
# Phase 6: Redis Key Namespace Manager Integration
# ═══════════════════════════════════════════════════════════════════════


def get_build_key():
    """Lazy import of build_key from redis_key_manager.

    Avoids circular imports at module load time.

    Returns:
        build_key function from redis_key_manager
    """
    from app.core.redis_key_manager import build_key
    return build_key


def get_get_ttl():
    """Lazy import of get_ttl from redis_key_manager.

    Avoids circular imports at module load time.

    Returns:
        get_ttl function from redis_key_manager
    """
    from app.core.redis_key_manager import get_ttl
    return get_ttl


async def namespaced_set(
    namespace: "RedisNamespace",
    company_id: str,
    key: str,
    value: Any,
    ttl_override: Optional[int] = None,
) -> bool:
    """Set a Redis value using the key manager with auto-TTL.

    Phase 6 addition. Uses build_key() for consistent key naming
    and get_ttl() for namespace-appropriate TTL defaults.

    Args:
        namespace: RedisNamespace enum value
        company_id: Tenant identifier (BC-001)
        key: Cache key within the namespace
        value: Value to store (JSON-serialized if not string)
        ttl_override: Optional TTL override in seconds

    Returns:
        True if set succeeded, False otherwise
    """
    try:
        from app.core.redis_key_manager import build_key, get_ttl

        client = await get_redis()
        redis_key = build_key(namespace, company_id, key)
        ttl = get_ttl(namespace, ttl_override)
        serialized = value if isinstance(value, str) else json.dumps(value)
        await client.set(redis_key, serialized, ex=ttl)
        return True
    except Exception:
        return False


async def namespaced_get(
    namespace: "RedisNamespace",
    company_id: str,
    key: str,
    default: Any = None,
) -> Any:
    """Get a Redis value using the key manager.

    Phase 6 addition. Uses build_key() for consistent key naming.

    Args:
        namespace: RedisNamespace enum value
        company_id: Tenant identifier (BC-001)
        key: Cache key within the namespace
        default: Default value if key not found

    Returns:
        Cached value or default
    """
    try:
        from app.core.redis_key_manager import build_key

        client = await get_redis()
        redis_key = build_key(namespace, company_id, key)
        value = await client.get(redis_key)
        if value is not None:
            try:
                return json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return value
        return default
    except Exception:
        return default


async def namespaced_delete(
    namespace: "RedisNamespace",
    company_id: str,
    key: str,
) -> bool:
    """Delete a Redis value using the key manager.

    Phase 6 addition. Uses build_key() for consistent key naming.

    Args:
        namespace: RedisNamespace enum value
        company_id: Tenant identifier (BC-001)
        key: Cache key within the namespace

    Returns:
        True if delete succeeded, False otherwise
    """
    try:
        from app.core.redis_key_manager import build_key

        client = await get_redis()
        redis_key = build_key(namespace, company_id, key)
        await client.delete(redis_key)
        return True
    except Exception:
        return False


async def run_startup_audit() -> None:
    """Run Redis key namespace audit on application startup.

    Phase 6 addition. Logs orphaned keys and keys missing TTLs.
    BC-008: Never crashes the application on audit failure.

    Should be called during FastAPI startup event.
    """
    try:
        from app.core.redis_key_manager import startup_audit

        client = await get_redis()
        await startup_audit(client)
    except Exception as exc:
        # BC-008: Startup audit failure must not prevent app startup
        logger.warning(
            "redis_startup_audit_skipped error=%s",
            str(exc)[:200])
