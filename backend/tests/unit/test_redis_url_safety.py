"""Redis URL security regression tests."""
from app.core.redis_url_safety import (
    normalize_redis_database,
    require_redis_tls_verification,
    safe_redis_target,
)


def test_safe_target_redacts_credentials_path_and_query():
    label = safe_redis_target(
        "rediss://default:top-secret@cache.example.com:6380/0?ssl_cert_reqs=none"
    )
    assert label == "rediss://cache.example.com:6380"
    assert "top-secret" not in label
    assert "default" not in label
    assert "none" not in label


def test_rediss_forces_certificate_verification_and_preserves_other_query():
    url = require_redis_tls_verification(
        "rediss://default:secret@cache.example.com:6380/0?ssl_cert_reqs=none&health_check_interval=30"
    )
    assert "ssl_cert_reqs=required" in url
    assert "ssl_cert_reqs=none" not in url
    assert "health_check_interval=30" in url


def test_plain_redis_url_is_unchanged():
    url = "redis://:password@cache.example.com:6379/0"
    assert require_redis_tls_verification(url) == url


def test_upstash_path_is_removed_and_query_preserved():
    assert normalize_redis_database(
        "rediss://default:secret@cache.upstash.io:6379/1?timeout=5"
    ) == "rediss://default:secret@cache.upstash.io:6379?timeout=5"


def test_other_redis_provider_is_forced_to_database_zero():
    assert normalize_redis_database(
        "redis://default:secret@cache.example.com:6379/2?health_check_interval=30"
    ) == "redis://default:secret@cache.example.com:6379/0?health_check_interval=30"


def test_redis_database_zero_added_when_path_missing():
    assert normalize_redis_database("redis://cache.example.com:6379") == (
        "redis://cache.example.com:6379/0"
    )


def test_malformed_and_empty_values_are_safe():
    assert safe_redis_target("") == "unconfigured"
    assert safe_redis_target("bad url") == "invalid-redis-url"
    assert require_redis_tls_verification("") == ""


def test_celery_broker_log_uses_redacted_target():
    from pathlib import Path
    source = (
        Path(__file__).resolve().parents[2] / "app" / "tasks" / "celery_app.py"
    ).read_text(encoding="utf-8")
    assert '"celery_broker_final target=%s"' in source
    assert '"celery_broker_final url=%s"' not in source
