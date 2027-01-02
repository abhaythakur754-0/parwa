"""
Alembic environment configuration.

Imports all models so autogenerate detects them.
Works with both PostgreSQL (production) and SQLite (CI tests).
"""

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from alembic import context

# Alembic may be invoked from the repository root, the backend directory, or
# the container workdir. Ensure backend/ is importable in all three cases.
import sys
from pathlib import Path

_backend_root = str(Path(__file__).resolve().parents[2])
if _backend_root not in sys.path:
    sys.path.insert(0, _backend_root)

# Import all models for autogenerate
# NOTE: this list must cover EVERY module in backend/database/models/ —
# a module missing here is invisible to `alembic revision --autogenerate`.
import database.models.core  # noqa: F401
import database.models.billing  # noqa: F401
import database.models.tickets  # noqa: F401
import database.models.ai_pipeline  # noqa: F401
import database.models.approval  # noqa: F401
import database.models.analytics  # noqa: F401
import database.models.training  # noqa: F401
import database.models.integration  # noqa: F401
import database.models.onboarding  # noqa: F401
import database.models.core_rate_limit  # noqa: F401
import database.models.phone_otp  # noqa: F401
import database.models.api_key_audit  # noqa: F401
import database.models.webhook_event  # noqa: F401
import database.models.remaining  # noqa: F401
import database.models.jarvis  # noqa: F401
import database.models.billing_extended  # noqa: F401
import database.models.user_details  # noqa: F401
import database.models.variant_engine  # noqa: F401
import database.models.technique  # noqa: F401
import database.models.chat_widget  # noqa: F401
import database.models.business_email_otp  # noqa: F401
import database.models.outbound_email  # noqa: F401
import database.models.jarvis_cc  # noqa: F401
import database.models.email_channel  # noqa: F401
import database.models.ooo_detection  # noqa: F401
import database.models.email_bounces  # noqa: F401
import database.models.sms_channel  # noqa: F401
import database.models.email_delivery_event  # noqa: F401
# Previously-missing modules (autogenerate blind spots) — keep in sync
# with the full backend/database/models/ directory listing:
import database.models.activity_log  # noqa: F401
import database.models.crm_analysis  # noqa: F401
import database.models.flexpay  # noqa: F401
import database.models.jarvis_activity  # noqa: F401
import database.models.langgraph_dlq  # noqa: F401
import database.models.outbound_webhook  # noqa: F401
import database.models.provider_config  # noqa: F401
import database.models.shadow_mode  # noqa: F401
import database.models.superglue_action_safety  # noqa: F401
import database.models.voice_channel  # noqa: F401
import database.models.control_room  # noqa: F401
import database.models.qa_score  # noqa: F401

from database.base import Base, _enforce_postgres_sslmode

config = context.config

# Override sqlalchemy.url from DATABASE_URL environment variable
# This is required for Docker deployments where the URL comes from env
import os
import logging

logger = logging.getLogger("alembic.env")

_database_url = os.environ.get("DATABASE_URL", "")
if _database_url:
    _database_url = _enforce_postgres_sslmode(_database_url)
    # ConfigParser treats "%" as interpolation syntax. Escape it when storing
    # URL-encoded credentials; ConfigParser restores it when reading the option.
    config.set_main_option("sqlalchemy.url", _database_url.replace("%", "%%"))
else:
    ini_url = config.get_main_option("sqlalchemy.url") or ""
    if ini_url.strip():
        config.set_main_option(
            "sqlalchemy.url", _enforce_postgres_sslmode(ini_url).replace("%", "%%")
        )
    else:
        logger.warning(
            "DATABASE_URL env var not set and sqlalchemy.url is empty in alembic.ini. "
            "Set DATABASE_URL or configure alembic.ini before running migrations."
        )

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
