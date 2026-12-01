"""Safe parsing helpers for Redis connection URLs."""
from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def require_redis_tls_verification(url: str) -> str:
    """Force certificate verification for rediss:// URLs."""
    if not isinstance(url, str) or not url:
        return url
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() != "rediss":
            return url
        query = [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key.lower() != "ssl_cert_reqs"
        ]
        query.append(("ssl_cert_reqs", "required"))
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))
    except (TypeError, ValueError):
        return url


def normalize_redis_database(url: str) -> str:
    """Normalize Redis db number without corrupting URL query strings."""
    if not isinstance(url, str) or not url:
        return url
    try:
        parsed = urlsplit(url)
        if not parsed.scheme or not parsed.netloc:
            return url
        import re
        if parsed.hostname and "upstash" in parsed.hostname.lower():
            path = re.sub(r"/\d+$", "", parsed.path)
        else:
            path = re.sub(r"/\d+$", "/0", parsed.path)
            if not re.search(r"/\d+$", path):
                path = path.rstrip("/") + "/0"
        return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))
    except (TypeError, ValueError):
        return url


def safe_redis_target(url: str) -> str:
    """Return scheme + host + port only, suitable for logs."""
    if not isinstance(url, str) or not url:
        return "unconfigured"
    try:
        parsed = urlsplit(url)
        if not parsed.scheme or not parsed.hostname:
            return "invalid-redis-url"
        host = parsed.hostname
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = f":{parsed.port}" if parsed.port is not None else ""
        return f"{parsed.scheme.lower()}://{host}{port}"
    except (TypeError, ValueError):
        return "invalid-redis-url"
