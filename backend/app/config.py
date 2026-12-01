"""
PARWA Application Configuration

Loads all configuration from environment variables using pydantic-settings.
Sensible dev defaults are provided so the app starts without a .env file.
Production validators fail closed when critical secrets are missing or weak.
"""

import logging
import os
import re
import warnings
from enum import Enum
from functools import lru_cache
from typing import Literal, Optional
from urllib.parse import urlsplit

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

def _configured_environment(info: Optional[ValidationInfo] = None) -> str:
    """Read ENVIRONMENT from validated settings data, then process environment."""
    if info is not None:
        configured = info.data.get("ENVIRONMENT")
        if configured:
            return str(configured).lower()
    return os.environ.get("ENVIRONMENT", "development").lower()


def _is_placeholder_secret(value: Optional[str]) -> bool:
    """Reject obvious sample/template values when used as production secrets."""
    if not value:
        return True
    normalized = value.strip().lower()
    if normalized in {
        "parwa_redis",
        "parwa_dev_redis",
        "parwa_dev",
        "parwa",
        "password",
        "changeme",
        "secret",
        "test",
        "fake",
    }:
        return True
    return normalized.startswith((
        "your_",
        "your-",
        "change-me",
        "change_",
        "change ",
        "change-this",
        "replace-me",
        "placeholder",
        "example-",
        "dev-",
    ))




class Environment(str, Enum):
    """Valid application environment values."""
    DEVELOPMENT = "development"
    STAGING = "staging"
    TEST = "test"
    PRODUCTION = "production"


# Valid environment values as a Literal union for pydantic validation
_VALID_ENVIRONMENTS = Literal[
    "development",
    "staging",
    "test",
    "production",
]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ──────────────────────────────────────────────
    ENVIRONMENT: str = "development"
    APP_VERSION: str = "0.3.0"

    @field_validator("ENVIRONMENT")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        """Ensure ENVIRONMENT is one of the allowed values."""
        valid = {e.value for e in Environment}
        if v not in valid:
            raise ValueError(
                f"ENVIRONMENT must be one of {sorted(valid)}, got '{v}'"
            )
        return v

    SECRET_KEY: Optional[str] = None
    DEBUG: bool = False

    # ── Database ─────────────────────────────────────────────────
    DATABASE_URL: str = "sqlite:///./parwa_dev.db"
    REDIS_PASSWORD: str = ""
    REDIS_URL: str = "redis://localhost:6379/0"

    # ── Supabase (external PostgreSQL + PostgREST) ──────────────
    # Used by jarvis_db.py and vault_db.py for direct Supabase API access.
    # When set, Jarvis storage and Escalation Vault use PostgREST instead of InMemory.
    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""
    # Server-only elevated key for backend services that need to write through PostgREST.
    SUPABASE_SERVICE_ROLE_KEY: str = ""

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        """Normalize DATABASE_URL for SQLAlchemy compatibility.

        1. Prisma uses 'file:' prefix for SQLite which SQLAlchemy doesn't
           understand. Convert 'file:/path' to 'sqlite:///path' format.
        2. PostgreSQL URLs with '@' in the password need the '@' URL-encoded
           as '%40' so SQLAlchemy's URL parser doesn't split the password
           at the wrong position. This handles the common case where a
           Supabase/Render DATABASE_URL has a password like 'Pass@123'.
        """
        if v and v.startswith("file:"):
            path = v[5:]  # strip 'file:'
            # Handle file:/absolute/path → sqlite:////absolute/path (3 slashes + absolute)
            if path.startswith("/"):
                return f"sqlite:///{path}"
            # Handle file:relative/path → sqlite:///relative/path
            return f"sqlite:///{path}"

        # PostgreSQL URL: fix unencoded '@' in password
        # Strategy: count '@' symbols. A valid PG URL has exactly one '@'
        # separating credentials from host. If there are 2+, the extra '@'
        # must be in the password and needs encoding as %40.
        if v and v.startswith("postgresql"):
            at_count = v.count("@")
            if at_count > 1:
                # Find the scheme:// prefix end
                scheme_end = v.find("://") + 3
                rest = v[scheme_end:]
                # Split from the RIGHT — last '@' is the credential/host separator
                # Everything after the last '@' is host:port/db
                last_at = rest.rfind("@")
                credentials_part = rest[:last_at]
                host_part = rest[last_at + 1:]  # skip the '@'
                # Encode any '@' within credentials (user:password)
                from urllib.parse import quote
                credentials_encoded = credentials_part.replace("@", "%40")
                # But wait — only the password should have @ encoded, not the
                # user:password separator. Let's be more precise:
                # credentials format: username:password
                if ":" in credentials_encoded:
                    user_part, pass_part = credentials_encoded.split(":", 1)
                    pass_encoded = pass_part.replace("@", "%40")
                    credentials_encoded = f"{user_part}:{pass_encoded}"
                v = f"{v[:scheme_end]}{credentials_encoded}@{host_part}"

        return v

    @field_validator("REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND", mode="before")
    @classmethod
    def normalize_redis_ssl_url(cls, v: str) -> str:
        """Normalize Redis URLs.

        - Upstash URLs (contain 'upstash.io') REQUIRE rediss:// (TLS) — keep as-is.
          Upstash free tier ONLY supports DB 0 → strip /1, /2 etc. from path.
          (Fixes the "Only 0th database is supported! Selected DB: 1" error
           that was making Celery unhealthy and breaking Jarvis awareness ticks.)
        - Render internal Redis uses rediss:// but doesn't have TLS → convert to redis://.
        - Plain redis:// URLs pass through unchanged.
        """
        if not v or not isinstance(v, str):
            return v

        # Upstash free tier: only DB 0 is supported. Strip any /N suffix.
        # This is the root cause of the Celery "Selected DB: 1" error.
        if "upstash" in v.lower():
            # Strip path component (e.g. /1, /2) — Upstash only allows DB 0
            # URL format: rediss://user:pass@host.upstash.io:6379/1
            if "?" in v:
                base, _, query = v.partition("?")
                base = re.sub(r"/\d+$", "", base)  # strip trailing /N
                v = base + "?" + query if query else base
            else:
                v = re.sub(r"/\d+$", "", v)  # strip trailing /N
            return v

        # Render internal Redis — convert rediss:// to redis://
        if v.startswith("rediss://"):
            v = "redis://" + v[len("rediss://"):]

        # Force DB 0 for all other Redis providers too (safety net)
        if "?" in v:
            base, _, query = v.partition("?")
            base = re.sub(r"/\d+$", "/0", base)
            if not base.endswith("/0"):
                base = base + "/0"
            v = base + "?" + query if query else base
        else:
            v = re.sub(r"/\d+$", "/0", v)
            if not re.search(r"/\d+$", v):
                v = v.rstrip("/") + "/0"

        return v

    # ── JWT (BC-011) ─────────────────────────────────────────────
    JWT_SECRET_KEY: Optional[str] = None
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    MAX_SESSIONS_PER_USER: int = 5

    # Used to harden refresh-token hashes against offline guessing.
    REFRESH_TOKEN_PEPPER: str = ""

    @field_validator("REFRESH_TOKEN_PEPPER")
    @classmethod
    def validate_refresh_token_pepper(cls, v: str, info: ValidationInfo = None) -> str:
        env = _configured_environment(info)
        if env == "production" and (_is_placeholder_secret(v) or len(v) < 32):
            raise ValueError(
                "SECURITY CRITICAL: REFRESH_TOKEN_PEPPER must be a non-placeholder "
                "random value of at least 32 characters in production."
            )
        return v

    # ── JWT RS256 (Week 6) ───────────────────────────────────────
    JWT_ALGORITHM: str = "HS256"  # "HS256" or "RS256"
    JWT_PRIVATE_KEY_PATH: str = ""  # Path to RSA private key PEM file
    JWT_PUBLIC_KEY_PATH: str = ""  # Path to RSA public key PEM file
    JWT_PRIVATE_KEY_BASE64: str = ""  # Base64-encoded RSA private key (alternative to file)
    JWT_PUBLIC_KEY_BASE64: str = ""  # Base64-encoded RSA public key (alternative to file)
    JWT_KID: str = "parwa-key-v1"  # Key ID for JWT header

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def validate_jwt_algorithm(cls, v: str) -> str:
        if v not in ("HS256", "RS256"):
            raise ValueError(
                f"JWT_ALGORITHM must be 'HS256' or 'RS256', got '{v}'"
            )
        return v

    # ── AI Providers ─────────────────────────────────────────────
    GOOGLE_AI_API_KEY: str = ""
    CEREBRAS_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    NVIDIA_API_KEY: str = ""
    AI21_API_KEY: str = ""
    MISTRAL_API_KEY: str = ""

    # ── Superglue (universal integration layer) ──────────────────
    SUPERGLUE_API_URL: str = ""
    SUPERGLUE_AUTH_TOKEN: str = ""
    # NOTE: Mistral key is on the EXTERNAL Superglue service, NOT on Render.
    # Render just calls the Superglue API (enqueue + status) — no LLM keys needed.

    LLM_PRIMARY_PROVIDER: str = "google"
    LLM_FALLBACK_PROVIDER: str = "groq"
    AI_LIGHT_MODEL: str = "groq/llama-3.1-8b"
    AI_MEDIUM_MODEL: str = "groq/llama-3.1-8b"
    AI_HEAVY_MODEL: str = "groq/gpt-oss-120b"
    AI_FAILOVER_MODEL: str = "groq/llama-3.1-8b"

    # ── AI QA Report Card (grading = $0; officer reviews capped) ──
    QA_ENABLED: bool = True
    QA_OFFICER_MODEL: str = ""             # "" = reuse AI_LIGHT_MODEL
    QA_OFFICER_ESCALATION_MODEL: str = ""  # "" = reuse AI_HEAVY_MODEL
    QA_OFFICER_DAILY_CAP: int = 500        # hard daily stop, zero new infra

    # ── Ghostwriter (gap → draft article for human approval) ──
    GHOSTWRITER_ENABLED: bool = True
    GHOSTWRITER_MODEL: str = ""            # "" = reuse AI_LIGHT_MODEL
    GHOSTWRITER_DAILY_CAP: int = 50        # drafts/day across all tenants

    # ── Email (Brevo) ────────────────────────────────────────────
    BREVO_API_KEY: str = ""  # Set via env var on Render
    FROM_EMAIL: str = "thakurabhaychowhan@parwa.buzz"
    # Comma-separated CIDR ranges for Brevo inbound webhook IP allowlist.
    # Falls back to DEFAULT_BREVO_IPS in hmac_verification.py if empty.
    BREVO_INBOUND_IPS: str = ""

    # ── SMS/Voice (Twilio) ──────────────────────────────────────
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_PHONE_NUMBER: str = ""
    TWILIO_API_KEY: str = ""
    TWILIO_VOICE_WEBHOOK_URL: str = ""

    # ── Payments (Razorpay) ────────────────────────────────────
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""
    RAZORPAY_TEST_MODE: str = "true"

    # NOTE: Paddle was removed on 2026-06-24. Razorpay is the billing provider.
    # (See RAZORPAY_* settings above and app.clients.razorpay_client.)

    # ── Shopify (F-131) ─────────────────────────────────────────
    SHOPIFY_WEBHOOK_SECRET: str = ""

    # ── CRM webhooks (Zendesk / HubSpot / generic) ──────────────
    # Shared secrets for verifying inbound CRM webhook signatures
    # (app.api.crm_webhooks.verify_crm_webhook). Unconfigured secret =
    # production REJECTS the webhook (fail-closed, same convention as
    # is_token_revoked C-02); non-production allows with a warning.
    ZENDESK_WEBHOOK_SECRET: str = ""   # webhook token or HMAC secret
    HUBSPOT_CLIENT_SECRET: str = ""    # HubSpot client secret (v2/v3 signature)
    CRM_WEBHOOK_SECRET: str = ""       # X-PARWA-Signature HMAC for /generic

    # ── Compliance ───────────────────────────────────────────────
    GDPR_RETENTION_DAYS: int = 365
    AUDIT_LOG_RETENTION_DAYS: int = 2555
    DATA_ENCRYPTION_KEY: Optional[str] = None

    # ── Validators ────────────────────────────────────────────────

    @field_validator("DATA_ENCRYPTION_KEY")
    @classmethod
    def validate_encryption_key(cls, v, info: ValidationInfo = None) -> str:
        """Require stable encryption material in production; generate only for development."""
        env = _configured_environment(info)
        if v is None or v == "":
            if env == "production":
                raise ValueError(
                    "SECURITY CRITICAL: DATA_ENCRYPTION_KEY must be explicitly "
                    "configured in production. Auto-generated keys make existing "
                    "encrypted data unreadable after a restart."
                )
            import secrets as _secrets
            v = _secrets.token_urlsafe(24)[:32]
            warnings.warn(
                "DATA_ENCRYPTION_KEY not set — auto-generated for development.",
                stacklevel=2,
            )
        if env == "production" and (_is_placeholder_secret(v) or len(v) < 32):
            raise ValueError(
                "SECURITY CRITICAL: DATA_ENCRYPTION_KEY must be a non-placeholder "
                "random value of at least 32 characters in production."
            )
        return v

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, v, info: ValidationInfo = None) -> str:
        """Require a persistent, non-default application secret in production."""
        env = _configured_environment(info)
        if v is None or v == "":
            if env == "production":
                raise ValueError(
                    "SECURITY CRITICAL: SECRET_KEY must be explicitly configured in production."
                )
            import secrets as _secrets
            v = _secrets.token_urlsafe(32)
            warnings.warn(
                "SECRET_KEY not set — auto-generated for development.",
                stacklevel=2,
            )
        if env == "production" and _is_placeholder_secret(v):
            raise ValueError("SECURITY CRITICAL: placeholder SECRET_KEY cannot be used in production.")
        if v.startswith("dev-") or v == "change-me":
            if env == "production":
                raise ValueError("SECURITY CRITICAL: known default SECRET_KEY cannot be used in production.")
            warnings.warn("Using development SECRET_KEY — change before production!", stacklevel=2)
        if env == "production" and len(v) < 32:
            raise ValueError("SECURITY CRITICAL: SECRET_KEY must be at least 32 characters in production.")
        return v

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def validate_jwt_key(cls, v, info: ValidationInfo = None) -> str:
        """BC-011: JWT_SECRET_KEY must be set and strong in production.

        In production:
          - RAISES if unset (auto-generation would silently invalidate
            every JWT on each restart and is unsafe for a multi-tenant
            SaaS — operators must explicitly set the key)
          - RAISES if the value is a known default ("dev-...", "change-me")
          - RAISES if the value is shorter than 16 chars
        In development: auto-generates a 32-char key if not set.
        """
        env = _configured_environment(info)
        if v is None or v == "":
            if env == "production":
                # CRITICAL: an auto-generated JWT secret in production means
                # every signed token invalidates on each restart AND the
                # operator has no visibility into the key. Worse, an attacker
                # who reads a single token can replay it until the next
                # restart. Refuse to start.
                raise ValueError(
                    "SECURITY CRITICAL (C-06): JWT_SECRET_KEY is not set in "
                    "production. Set a strong (32+ char) value via the "
                    "JWT_SECRET_KEY env var. Auto-generation is disabled in "
                    "production because it silently invalidates all user "
                    "sessions on every restart."
                )
            import secrets as _secrets
            v = _secrets.token_urlsafe(32)
            warnings.warn(
                "JWT_SECRET_KEY not set — auto-generated for development.",
                stacklevel=2,
            )
        # CRITICAL: known default secrets must never run in production.
        # These values are committed to the public repo — attackers can
        # forge any JWT (including is_platform_admin=true) if accepted.
        if v.startswith("dev-") or v == "change-me":
            if env == "production":
                raise ValueError(
                    "SECURITY CRITICAL (C-06): JWT_SECRET_KEY is a known "
                    f"default ({v!r}) in production. This value is public in "
                    "the repo and lets attackers forge JWTs with arbitrary "
                    "claims (including is_platform_admin=true). Set a strong "
                    "JWT_SECRET_KEY via the JWT_SECRET_KEY env var."
                )
            warnings.warn(
                "Using development JWT_SECRET_KEY — change in production!",
                stacklevel=2,
            )
        # CRITICAL: too-short keys are brute-forceable. Refuse to start.
        if env == "production" and _is_placeholder_secret(v):
            raise ValueError("SECURITY CRITICAL: placeholder JWT_SECRET_KEY cannot be used in production.")
        if env == "production" and len(v) < 32:
            raise ValueError(
                f"SECURITY CRITICAL (C-06): JWT_SECRET_KEY is only {len(v)} "
                "characters; at least 32 are required in production."
            )
        return v

    @field_validator("REDIS_URL")
    @classmethod
    def validate_production_redis_auth(cls, v: str, info: ValidationInfo = None) -> str:
        """Require credentials on the URL actually used by the Redis client."""
        if _configured_environment(info) == "production":
            parsed = urlsplit(v)
            configured_password = (
                (info.data.get("REDIS_PASSWORD") if info is not None else None)
                or os.environ.get("REDIS_PASSWORD")
            )
            # get_redis() passes REDIS_PASSWORD explicitly when configured,
            # so validate that value first; otherwise validate the URL password.
            redis_password = configured_password or parsed.password
            if not redis_password or _is_placeholder_secret(redis_password):
                raise ValueError(
                    "SECURITY CRITICAL: REDIS_URL Redis credentials must be configured "
                    "in the URL or via REDIS_PASSWORD, and must not be sample/template values."
                )
        return v

    # ── Feature Flags ────────────────────────────────────────────
    FEATURE_FLAGS_PATH: str = "feature_flags"

    # ── Training ─────────────────────────────────────────────────
    TRAINING_THRESHOLD: int = 50

    # ── Monitoring ───────────────────────────────────────────────
    SENTRY_DSN: str = ""
    SENTRY_TRACES_SAMPLE_RATE: float = 0.1
    SENTRY_PROFILES_SAMPLE_RATE: float = 0.1
    SENTRY_ENVIRONMENT: str = ""  # Falls back to ENVIRONMENT if empty
    GRAFANA_API_KEY: str = ""

    # ── Google OAuth (F-011) ───────────────────────────────────
    # Client ID baked in as default so Render needs ZERO manual env setup.
    # This is a PUBLIC identifier (it ships in browser JS anyway), not a secret.
    # A GOOGLE_CLIENT_ID env var on Render still overrides this if ever set.
    GOOGLE_CLIENT_ID: str = "810864777209-tpgn9avs8evtin6kjvgr3s162kp8ju0a.apps.googleusercontent.com"
    GOOGLE_CLIENT_SECRET: str = ""  # not needed: id_token verified via tokeninfo

    # ── GCP Storage (file uploads, model weights) ──────────────
    GCP_STORAGE_BUCKET: str = ""

    # ── File Storage ─────────────────────────────────────────────
    STORAGE_BACKEND: str = "local"  # "local" or "gcp"
    STORAGE_LOCAL_PATH: str = "./storage"

    # ── Celery (Week 3: BC-004) ────────────────────────────────
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"  # Render Redis only supports DB 0
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/0"
    CELERY_TASK_ALWAYS_EAGER: bool = False  # testing: sync execution
    CELERY_TASK_EAGER_PROPAGATES: bool = True
    CELERY_WORKER_PREFETCH_MULTIPLIER: int = 1
    CELERY_TASK_ACKS_LATE: bool = True
    CELERY_TASK_REJECT_ON_WORKER_LOST: bool = True
    CELERY_TASK_SOFT_TIME_LIMIT: int = 300  # 5 minutes
    CELERY_TASK_TIME_LIMIT: int = 330  # 5.5 minutes (hard kill)

    # ── CORS (frontend origin) ─────────────────────────────────
    CORS_ORIGINS: str = "http://localhost:3000,https://parwa.buzz,https://parwa.vercel.app"

    @field_validator("CORS_ORIGINS")
    @classmethod
    def validate_cors_origins(cls, v: str) -> str:
        """Reject wildcard origins when credentialed CORS is enabled."""
        origins = [origin.strip() for origin in (v or "").split(",") if origin.strip()]
        if "*" in origins:
            raise ValueError("CORS_ORIGINS cannot contain '*' when credentials are enabled.")
        return v

    # ── Frontend ────────────────────────────────────────────────
    FRONTEND_URL: str = "http://localhost:3000"

    # ── Backend public URL (provider webhooks MUST land here) ────
    # Twilio/Exotel/Vonage POST speech + status webhooks to the PYTHON
    # backend, not the Next.js frontend. FRONTEND_URL points at the
    # frontend host and must never be used for provider callbacks.
    BACKEND_PUBLIC_URL: str = ""  # e.g. https://parwa-backend.onrender.com

    # ── MCP Server ───────────────────────────────────────────────
    MCP_SERVER_URL: str = ""
    MCP_AUTH_TOKEN: str = ""

    @field_validator("MCP_AUTH_TOKEN")
    @classmethod
    def validate_mcp_auth_token(
        cls, v: str, info: ValidationInfo = None
    ) -> str:
        """Require a strong shared secret for MCP connections in production."""
        env = _configured_environment(info)
        if not v:
            if env == "production":
                raise ValueError(
                    "SECURITY CRITICAL: MCP_AUTH_TOKEN must be configured in production."
                )
            warnings.warn(
                "MCP_AUTH_TOKEN is empty — MCP server connections are unauthenticated. "
                "Set MCP_AUTH_TOKEN before deploying!",
                stacklevel=2,
            )
            return v
        if env == "production" and (_is_placeholder_secret(v) or len(v) < 32):
            raise ValueError(
                "SECURITY CRITICAL: MCP_AUTH_TOKEN must be a non-placeholder "
                "random value of at least 32 characters in production."
            )
        return v

    # ── Pricing Integrity (H-09) ────────────────────────────────
    PRICING_SIGNING_KEY: Optional[str] = None

    @field_validator("PRICING_SIGNING_KEY")
    @classmethod
    def validate_pricing_signing_key(cls, v, info: ValidationInfo = None) -> str:
        env = _configured_environment(info)
        if v is None or v == "":
            if env == "production":
                raise ValueError(
                    "SECURITY CRITICAL: PRICING_SIGNING_KEY must be configured "
                    "in production; pricing token signing cannot be disabled."
                )
            warnings.warn(
                "PRICING_SIGNING_KEY is not set — pricing token signing is disabled. "
                "Set a cryptographically random value before production deployment.",
                stacklevel=2,
            )
            return v
        if v.startswith("dev-"):
            if env == "production":
                raise ValueError(
                    "SECURITY CRITICAL: development PRICING_SIGNING_KEY cannot "
                    "be used in production."
                )
            warnings.warn(
                "Using development PRICING_SIGNING_KEY — change before production!",
                stacklevel=2,
            )
        if env == "production" and (_is_placeholder_secret(v) or len(v) < 32):
            raise ValueError(
                "SECURITY CRITICAL: PRICING_SIGNING_KEY must be a non-placeholder "
                "random value of at least 32 characters in production."
            )
        return v

    # ── Misc ─────────────────────────────────────────────────────
    NEXT_PUBLIC_API_URL: str = ""
    COLAB_WEBHOOK_URL: str = ""
    MODEL_REGISTRY_PATH: str = "models"

    # ── IP Allowlist (BC-012) ──────────────────────────────────
    IP_ALLOWLIST_ENABLED: bool = False

    # ── Operational Tuning (R-07) ──────────────────────────────────
    # Previously hardcoded in individual routers — now configurable
    # via environment variables so ops teams can tune without code changes.

    # Pricing token validity (was hardcoded 3600 in pricing.py)
    PRICING_TOKEN_TTL_SECONDS: int = 3600

    # Pricing max quantity per variant (was hardcoded 10 in pricing.py)
    PRICING_MAX_VARIANT_QUANTITY: int = 10

    # Pricing input sanitization max length (was hardcoded 100 in pricing.py)
    PRICING_INPUT_MAX_LENGTH: int = 100

    # MFA session TTL (was hardcoded 300 in mfa.py)
    MFA_SESSION_TTL_SECONDS: int = 300

    # Knowledge Base file upload limits (was hardcoded in knowledge_base.py)
    KB_MAX_FILE_SIZE: int = 52428800  # 50 MB
    KB_MAX_RETRY_COUNT: int = 3

    # Webhook limits (was hardcoded in webhooks.py)
    WEBHOOK_MAX_PAYLOAD_SIZE: int = 1048576  # 1 MB
    WEBHOOK_MAX_AGE_SECONDS: int = 300  # 5 minutes

    # Webhook payload max size for status/retry responses
    WEBHOOK_STATUS_INCLUDE_PAYLOAD: bool = False

    # ── Email Channel Tuning (CH-02) ──────────────────────────────
    # Previously hardcoded MAX_REPLY_DEPTH = 20 in email_channel_service.py
    # Now configurable per-tenant via environment variable.
    EMAIL_MAX_REPLY_DEPTH: int = 20

    # ── Email Circuit Breaker Tuning (CH-03) ─────────────────────
    # Previously hardcoded as global _cb_state in email_service.py
    # Now configurable so ops can tune thresholds without code changes.
    EMAIL_CB_FAILURE_THRESHOLD: int = 3
    EMAIL_CB_RESET_SECONDS: int = 60

    # ── Delivery Pipeline Tuning (BC-015) ───────────────────────────
    # Node 6.5 Deliver — production hardening knobs. All env-var driven
    # so ops can tune without redeploy. See BC-015 in CLAUDE.md.
    DELIVERY_SMS_CHAR_LIMIT: int = 1600              # 10-segment x 160 GSM-7
    DELIVERY_MAX_RETRIES: int = 3                    # per-channel retries before fallback
    DELIVERY_BACKOFF_BASE_SECONDS: float = 1.0       # exponential backoff base
    DELIVERY_BACKOFF_MAX_SECONDS: float = 10.0       # backoff cap
    DELIVERY_CB_FAILURE_THRESHOLD: int = 5           # per-channel failures before CB opens
    DELIVERY_CB_RESET_SECONDS: int = 120             # CB half-open cooldown
    DELIVERY_DLQ_QUEUE_NAME: str = "parwa_dlq"       # reuse existing Celery DLQ
    DELIVERY_AUDIT_ENABLED: bool = True              # write audit rows on every attempt
    DELIVERY_METRICS_ENABLED: bool = True            # emit Prometheus counters
    DELIVERY_TIMEOUT_SECONDS: int = 30               # per-dispatch wall-clock cap

    # ── Node 6.5 Phase 2 — CRM push-back (BC-016) ─────────────────
    # After customer dispatch succeeds, push "resolved" status back to the
    # originating CRM (Zendesk/HubSpot/Generic). CRM push is best-effort:
    # if it fails, we persist to DLQ with error_type=crm_push_failed so
    # ops can replay. Customer already received the answer, so this is a
    # consistency issue, not a delivery issue.
    CRM_PUSH_ENABLED: bool = True                    # master switch
    CRM_PUSH_MAX_RETRIES: int = 2                    # retries before DLQ
    CRM_PUSH_BACKOFF_BASE_SECONDS: float = 2.0       # CRM APIs are flakier than email
    CRM_PUSH_BACKOFF_MAX_SECONDS: float = 30.0
    CRM_PUSH_TIMEOUT_SECONDS: int = 15               # CRM APIs should respond fast
    CRM_PUSH_DLQ_ON_FAILURE: bool = True             # persist to DLQ on all-retries-exhausted

    # ── BC-017: Escalation CRM push-back (Node 8 + guidance flow) ──
    # Two additional CRM transitions are made production-ready:
    #   1. push_escalation (Node 8)  — fire-and-forget → retry + DLQ
    #   2. push_resume_result        — fire-and-forget → retry + DLQ
    #   3. push_permanent_failure    — NEW: reset CRM to "open/new" when
    #      AI exhausts MAX_GUIDANCE_RETRIES attempts and gives up.
    #    This means: when AI can't solve, CRM ticket goes back to "new"
    #    in the human queue (with tags + internal note explaining why),
    #    exactly like before PARWA touched it.
    GUIDANCE_MAX_RETRIES: int = 3                    # max guidance attempts before permanent failure
    GUIDANCE_CRM_DLQ_ON_FAILURE: bool = True         # persist resume/escalation push to DLQ on fail

    @field_validator("DELIVERY_SMS_CHAR_LIMIT")
    @classmethod
    def validate_delivery_sms_limit(cls, v: int) -> int:
        if v < 160:
            raise ValueError("DELIVERY_SMS_CHAR_LIMIT must be >= 160 (one segment)")
        return v

    @field_validator("DELIVERY_MAX_RETRIES")
    @classmethod
    def validate_delivery_retries(cls, v: int) -> int:
        if v < 0 or v > 10:
            raise ValueError("DELIVERY_MAX_RETRIES must be in [0, 10]")
        return v

    @field_validator("DELIVERY_BACKOFF_BASE_SECONDS")
    @classmethod
    def validate_delivery_backoff_base(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("DELIVERY_BACKOFF_BASE_SECONDS must be > 0")
        return v

    @field_validator("GUIDANCE_MAX_RETRIES")
    @classmethod
    def validate_guidance_max_retries(cls, v: int) -> int:
        if v < 1 or v > 10:
            raise ValueError("GUIDANCE_MAX_RETRIES must be in [1, 10]")
        return v

    # ── Properties ───────────────────────────────────────────────
    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_test(self) -> bool:
        return self.ENVIRONMENT == "test"


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings singleton, forcing required vars via validation."""
    return Settings()  # pydantic raises ValidationError if required missing
