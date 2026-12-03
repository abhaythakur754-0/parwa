#!/usr/bin/env python
"""
PARWA Celery Worker — Production Entry Point

Starts a Celery worker with all PARWA queues.
This module is the entry point used by worker.Dockerfile:
    CMD ["python", "-m", "backend.worker.main"]

Queues (must match QUEUE_NAMES in app/tasks/celery_app.py):
    parwa_default — General tasks
    ai_heavy      — Heavy AI workloads (DSPy, LangGraph)
    ai_light      — Light AI workloads (classification, sentiment)
    email         — Email sending (Brevo)
    webhook       — Webhook processing (Shopify, Twilio, Brevo)
    analytics     — Analytics aggregation
    training      — Model training tasks
    parwa_dlq     — Dead Letter Queue (failed-task quarantine)
"""

import asyncio
import logging
import os
import sys
import time

# Ensure project root is on Python path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# Set required env vars with safe defaults for container startup
os.environ.setdefault("ENVIRONMENT", "production")
logger = logging.getLogger("parwa.worker")


def _validate_restricted_storage() -> None:
    """Fail closed before consuming production tasks if private storage is unavailable."""
    if os.environ.get("ENVIRONMENT", "development").lower() != "production":
        return
    from app.core.jarvis_pipeline.jarvis_storage import (
        _get_config,
        sync_restricted_login_password,
    )
    storage_url, _ = _get_config()
    if not storage_url:
        raise RuntimeError(
            "Restricted Jarvis PostgreSQL storage is not configured; "
            "worker will not consume tasks"
        )

    from app.core.jarvis_pipeline.jarvis_db import get_db
    from app.core.escalation_vault.vault_db import get_vault_db

    async def check() -> None:
        sync_restricted_login_password()
        jarvis = await get_db().health_check()
        vault = await get_vault_db().health_check()
        if jarvis.get("status") != "healthy" or vault.get("status") != "healthy":
            raise RuntimeError(
                "Restricted Jarvis storage preflight failed; worker will not consume tasks"
            )

    # The API service runs Alembic at startup. Render starts services
    # independently, so tolerate the worker briefly racing that migration.
    for attempt in range(1, 13):
        try:
            asyncio.run(check())
            logger.info("Restricted Jarvis storage preflight passed")
            return
        except Exception as exc:
            if attempt == 12:
                raise
            logger.warning(
                "Restricted Jarvis storage not ready (attempt %s/12): %s",
                attempt, type(exc).__name__,
            )
            time.sleep(5)


def main():
    """Start the Celery worker with all PARWA queues."""
    _validate_restricted_storage()
    from app.tasks.celery_app import QUEUE_NAMES, app as celery_app

    celery_app.worker_main([
        "worker",
        "--loglevel=info",
        # All queues defined by the app (parwa_default, ai_heavy, ai_light,
        # email, webhook, analytics, training, parwa_dlq) — imported from
        # celery_app so this list can never drift from the broker config.
        f"--queues={','.join(QUEUE_NAMES)}",
        # Prevent memory leaks from long-running tasks
        "--max-tasks-per-child=1000",
        # Let broker handle liveness (reduces noise in logs)
        "--without-heartbeat",
    ])


if __name__ == "__main__":
    main()
