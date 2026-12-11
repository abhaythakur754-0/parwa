import pytest

from app.config import Settings


def test_production_requires_persistent_encryption_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="DATA_ENCRYPTION_KEY"):
        Settings.validate_encryption_key(None)


def test_production_rejects_short_encryption_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="at least 32"):
        Settings.validate_encryption_key("too-short")


def test_production_requires_mcp_auth_token(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="MCP_AUTH_TOKEN"):
        Settings.validate_mcp_auth_token("")


def test_production_rejects_placeholder_mcp_auth_token(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="at least 32 characters"):
        Settings.validate_mcp_auth_token("your_mcp_token_here")


def test_production_accepts_strong_mcp_auth_token(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    token = "mcp-" + ("x" * 40)
    assert Settings.validate_mcp_auth_token(token) == token


def test_development_allows_missing_mcp_auth_token_with_warning(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    with pytest.warns(UserWarning, match="MCP_AUTH_TOKEN is empty"):
        assert Settings.validate_mcp_auth_token("") == ""


def test_production_requires_authenticated_redis_url(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    with pytest.raises(ValueError, match="REDIS_URL"):
        Settings.validate_production_redis_auth("redis://localhost:6379/0")


@pytest.mark.parametrize(
    "url",
    [
        "redis://default:random-long-test-password@redis.example:6379/0",
        "redis://localhost:6379/0",
    ],
)
def test_production_accepts_redis_url_or_separate_password(monkeypatch, url):
    monkeypatch.setenv("ENVIRONMENT", "production")
    if "@" not in url:
        monkeypatch.setenv("REDIS_PASSWORD", "configured-secret")
    else:
        monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    assert Settings.validate_production_redis_auth(url) == url


@pytest.mark.parametrize("value", [None, "", "dev-pricing-key", "short"])
def test_production_requires_strong_pricing_signing_key(monkeypatch, value):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="PRICING_SIGNING_KEY"):
        Settings.validate_pricing_signing_key(value)


def test_development_generates_encryption_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    with pytest.warns(UserWarning, match="auto-generated for development"):
        key = Settings.validate_encryption_key(None)
    assert isinstance(key, str)
    assert len(key) >= 32


def test_development_allows_missing_pricing_key_with_warning(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    with pytest.warns(UserWarning, match="pricing token signing is disabled"):
        assert Settings.validate_pricing_signing_key(None) is None


def test_production_requires_application_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings.validate_secret_key(None)


def test_production_rejects_short_application_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="at least 32"):
        Settings.validate_secret_key("short")


def test_production_requires_refresh_token_pepper(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="REFRESH_TOKEN_PEPPER"):
        Settings.validate_refresh_token_pepper("")


def test_production_rejects_sample_encryption_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="DATA_ENCRYPTION_KEY"):
        Settings.validate_encryption_key("your_32_character_encryption_key_here")


def test_production_rejects_sample_jwt_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings.validate_jwt_key("your_jwt_secret_key_here")


def test_production_rejects_sample_redis_password(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    with pytest.raises(ValueError, match="Redis credentials"):
        Settings.validate_production_redis_auth("redis://:your_redis_password@localhost:6379/0")


def test_production_rejects_sample_pricing_key(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="PRICING_SIGNING_KEY"):
        Settings.validate_pricing_signing_key("change-this-to-a-random-64-char-string")


def test_production_rejects_repository_default_redis_password(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    with pytest.raises(ValueError, match="REDIS_URL"):
        Settings.validate_production_redis_auth("redis://:parwa_redis@localhost:6379/0")


def test_production_rejects_jwt_secret_shorter_than_32_characters(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="at least 32"):
        Settings.validate_jwt_key("a" * 31)


def test_production_accepts_32_character_jwt_secret(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert Settings.validate_jwt_key("a" * 32) == "a" * 32


def test_production_rejects_placeholder_separate_redis_password_even_if_url_has_one(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("REDIS_PASSWORD", "parwa_redis")
    with pytest.raises(ValueError, match="Redis credentials"):
        Settings.validate_production_redis_auth(
            "redis://default:real-url-password@redis.example:6379/0"
        )


def test_backend_cors_rejects_wildcard_with_credentials():
    with pytest.raises(ValueError, match="cannot contain"):
        Settings.validate_cors_origins("*")


def test_backend_cors_accepts_explicit_origins():
    value = "https://parwa.buzz,https://parwa.vercel.app"
    assert Settings.validate_cors_origins(value) == value


def test_mcp_server_requires_strong_production_token(monkeypatch):
    import sys
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[3]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from mcp_server.config import MCPSettings

    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="at least 32 characters"):
        MCPSettings(MCP_AUTH_TOKEN="short")


def test_mcp_server_accepts_strong_production_token(monkeypatch):
    import sys
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[3]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from mcp_server.config import MCPSettings

    monkeypatch.setenv("ENVIRONMENT", "production")
    token = "mcp-" + ("x" * 40)
    assert MCPSettings(MCP_AUTH_TOKEN=token).MCP_AUTH_TOKEN == token


def test_mcp_server_cors_rejects_explicit_wildcard():
    import sys
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[3]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from mcp_server.config import MCPSettings

    with pytest.raises(ValueError, match="cannot contain"):
        MCPSettings(CORS_ORIGINS="*").cors_origin_list


def test_postgres_sslmode_prevents_explicit_downgrade():
    from database.base import _enforce_postgres_sslmode

    assert _enforce_postgres_sslmode("postgresql://db/app") == "postgresql://db/app?sslmode=require"
    assert _enforce_postgres_sslmode("postgresql://db/app?sslmode=disable").endswith("sslmode=require")
    assert _enforce_postgres_sslmode("postgresql://db/app?sslmode=prefer").endswith("sslmode=require")
    assert _enforce_postgres_sslmode("postgresql://db/app?sslmode=verify-full").endswith("sslmode=verify-full")
    assert _enforce_postgres_sslmode("postgresql://localhost/app") == "postgresql://localhost/app"
    assert _enforce_postgres_sslmode("postgresql://127.0.0.1/app?sslmode=disable").endswith("sslmode=disable")
    assert _enforce_postgres_sslmode("sqlite:///./app.db") == "sqlite:///./app.db"


def test_all_direct_postgres_connections_enforce_tls():
    from pathlib import Path

    backend = Path(__file__).resolve().parents[2]
    checks = {
        backend / "app/core/parwa_pipeline/graph_v2.py": (
            "secure_db_url = _enforce_postgres_sslmode(db_url)",
            "psycopg.connect(\n                secure_db_url",
        ),
        backend / "app/shared/knowledge_base/vector_search.py": (
            "database_url = _enforce_postgres_sslmode(database_url)",
            "engine = create_engine(database_url)",
        ),
        backend / "shared/knowledge_base/vector_search.py": (
            "url = _enforce_postgres_sslmode(url)",
            "self._engine = create_engine(url, pool_pre_ping=True)",
        ),
        backend / "app/tasks/analytics_tasks.py": (
            "database_url = _enforce_postgres_sslmode(database_url)",
            "engine = create_engine(database_url)",
        ),
        backend / "app/api/debug.py": (
            'password=_SUPABASE_PASS, sslmode="require"',
        ),
        backend / "app/core/jarvis_pipeline/jarvis_storage.py": (
            "_enforce_postgres_sslmode(settings.DATABASE_URL)",
        ),
        backend / "scripts/clean_user_data.py": (
            "_enforce_postgres_sslmode(database_url)",
        ),
        backend / "fix_database_connection.py": (
            "'sslmode': 'require'",
        ),
        backend / "database/alembic/env.py": (
            "_database_url = _enforce_postgres_sslmode(_database_url)",
            "_enforce_postgres_sslmode(ini_url)",
        ),
    }

    for path, required_fragments in checks.items():
        source = path.read_text(encoding="utf-8")
        for fragment in required_fragments:
            assert fragment in source, (
                f"TLS enforcement missing in {path.name}: {fragment}"
            )



def test_repository_diagnostic_scripts_do_not_embed_database_credentials():
    import re
    from pathlib import Path

    repo = Path(__file__).resolve().parents[3]
    scripts = repo / "scripts"
    backend = repo / "backend"
    credentialed_uri = re.compile(
        r"postgresql(?:\\+\\w+)?://[^/\\s\\\"']+:[^@\\s\\\"']+@"
    )
    password_assignment = re.compile(
        r"(?im)^\\s*(?:DB_PASSWORD|SUPABASE_PASSWORD|POSTGRES_PASSWORD|PW)\\s*="
    )
    env_backed_scripts = (
        "verify_ticket.py",
        "full_integration_test.py",
        "show_real_data.py",
        "create_real_ticket.py",
        "create_escalation_test_ticket.py",
        "comprehensive_verification.py",
        "test_supabase_v2.py",
        "check_columns.py",
        "test_supabase_connection.py",
        "solve_ticket.py",
        "variant_supabase_demo.py",
        "check_schema.py",
        "end_to_end_three_source_test.py",
    )

    for filename in env_backed_scripts:
        source = (scripts / filename).read_text(encoding="utf-8")
        assert not password_assignment.search(source), filename
        assert not credentialed_uri.search(source), filename
        assert "get_database_url()" in source, filename

    worklog = (repo / "worklog.md").read_text(encoding="utf-8")
    assert not credentialed_uri.search(worklog), "worklog.md"
    assert not password_assignment.search(worklog), "worklog.md"

    rls_source = (scripts / "fix-supabase-rls.py").read_text(encoding="utf-8")
    assert "secure_database_url(raw_url)" in rls_source
    assert 'sslmode="require"' in rls_source

    registry_source = (scripts / "tool_registry_db.py").read_text(encoding="utf-8")
    assert "_enforce_postgres_sslmode(url)" in registry_source

    connection_helper = (scripts / "db_connection.py").read_text(encoding="utf-8")
    assert "_enforce_postgres_sslmode" in connection_helper



def test_public_function_search_path_migration_pins_temp_last(monkeypatch):
    import importlib.util
    from pathlib import Path
    from types import SimpleNamespace

    migration_path = (
        Path(__file__).resolve().parents[2]
        / "database"
        / "alembic"
        / "versions"
        / "056_harden_public_function_search_path.py"
    )
    spec = importlib.util.spec_from_file_location(
        "harden_public_function_search_path", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(migration)

    class FakeResult:
        def fetchall(self):
            return [
                ("public.cleanup_old_tickets(integer)",),
                ("public.check_user_usage_limit(text, text)",),
            ]

    class FakeBind:
        dialect = SimpleNamespace(name="postgresql")

        def __init__(self):
            self.statements = []

        def exec_driver_sql(self, statement):
            self.statements.append(statement)
            if statement.lstrip().startswith("SELECT"):
                return FakeResult()
            return None

    bind = FakeBind()
    monkeypatch.setattr(migration.op, "get_bind", lambda: bind)
    migration.upgrade()

    assert len(bind.statements) == 3
    selection = bind.statements[0]
    assert "n.nspname = 'public'" in selection
    assert "l.lanname = 'plpgsql'" in selection
    assert "p.prokind = 'f'" in selection
    assert "NOT p.prosecdef" in selection
    assert "p.proowner" in selection
    assert "lower(split_part(setting.value, '=', 1)) = 'search_path'" in selection
    for statement in bind.statements[1:]:
        assert statement.endswith(
            "SET search_path TO pg_catalog, public, pg_temp"
        )


def test_public_function_search_path_migration_skips_non_postgres(monkeypatch):
    import importlib.util
    from pathlib import Path
    from types import SimpleNamespace

    migration_path = (
        Path(__file__).resolve().parents[2]
        / "database"
        / "alembic"
        / "versions"
        / "056_harden_public_function_search_path.py"
    )
    spec = importlib.util.spec_from_file_location(
        "harden_public_function_search_path_sqlite", migration_path
    )
    migration = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(migration)

    class FakeBind:
        dialect = SimpleNamespace(name="sqlite")

        def exec_driver_sql(self, _statement):
            raise AssertionError("SQLite migration must not issue PostgreSQL SQL")

    monkeypatch.setattr(migration.op, "get_bind", lambda: FakeBind())
    migration.upgrade()


def test_production_rejects_change_me_template_secrets(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    for validator, value in (
        (Settings.validate_secret_key, "CHANGE_ME_generate_with_openssl_rand_hex_32"),
        (Settings.validate_jwt_key, "CHANGE_ME_generate_with_openssl_rand_hex_32"),
        (Settings.validate_encryption_key, "CHANGE_ME_32_chars_long_encryption_!"),
    ):
        with pytest.raises(ValueError):
            validator(value)


def test_variant_limit_uses_only_verified_tenant_state():
    from app.middleware.variant_check import VariantCheckMiddleware

    scope = {
        "type": "http",
        "state": {"company_id": "verified-tenant"},
        "headers": [
            (b"x-company-id", b"attacker-tenant"),
            (b"authorization", b"Bearer forged.jwt.payload"),
        ],
    }
    assert VariantCheckMiddleware._extract_company_id(scope) == "verified-tenant"


def test_variant_limit_ignores_unverified_jwt_and_client_tenant_header():
    from app.middleware.variant_check import VariantCheckMiddleware

    scope = {
        "type": "http",
        "state": {},
        "headers": [
            (b"x-company-id", b"attacker-tenant"),
            (b"authorization", b"Bearer forged.jwt.payload"),
        ],
    }
    assert VariantCheckMiddleware._extract_company_id(scope) is None


def test_mcp_server_rejects_long_change_me_template_token(monkeypatch):
    import sys
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[3]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))
    from mcp_server.config import MCPSettings

    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(ValueError, match="non-placeholder"):
        MCPSettings(MCP_AUTH_TOKEN="CHANGE_ME_" + ("x" * 48))
