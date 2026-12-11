"""Shared safe database URL handling for standalone PARWA scripts."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

_BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from database.base import _enforce_postgres_sslmode  # noqa: E402


def secure_database_url(url: str) -> str:
    if not url or not url.lower().startswith(("postgresql://", "postgresql+")):
        raise RuntimeError("A PostgreSQL DATABASE_URL is required")
    return _enforce_postgres_sslmode(url)


def get_database_url() -> str:
    url = os.environ.get("PARWA_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "Set PARWA_DATABASE_URL or DATABASE_URL before running this script; "
            "credentials are never stored in source code."
        )
    return secure_database_url(url)


def get_database_host(url: str | None = None) -> str:
    value = url or get_database_url()
    return urlsplit(value).hostname or "unknown"
