"""Privacy-safe Langfuse tracing helpers.

Tracing is optional and must never break customer support execution. This module
records static operation names and non-content metadata only; it never captures
customer prompts, replies, or tool payloads.
"""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from typing import Any, Iterator


@contextmanager
def safe_observation(
    name: str,
    metadata: dict[str, Any] | None = None,
) -> Iterator[Any | None]:
    """Create a Langfuse span when configured, otherwise behave as a no-op."""
    required = (
        os.getenv("LANGFUSE_PUBLIC_KEY", "").strip(),
        os.getenv("LANGFUSE_SECRET_KEY", "").strip(),
        (
            os.getenv("LANGFUSE_BASE_URL")
            or os.getenv("LANGFUSE_HOST")
            or ""
        ).strip(),
    )
    if not all(required):
        yield None
        return

    try:
        from langfuse import get_client

        manager = get_client().start_as_current_observation(
            as_type="span",
            name=name,
            metadata=metadata or {},
        )
        span = manager.__enter__()
    except Exception:
        # Observability is best-effort; never block a customer ticket.
        yield None
        return

    try:
        yield span
    except BaseException:
        try:
            span.update(
                level="ERROR",
                status_message="Operation failed; inspect server logs.",
                metadata={"outcome": "error"},
            )
        except Exception:
            pass
        try:
            manager.__exit__(*sys.exc_info())
        except Exception:
            pass
        raise
    else:
        try:
            span.update(metadata={"outcome": "success"})
        except Exception:
            pass
        try:
            manager.__exit__(None, None, None)
        except Exception:
            # SDK export failures must not affect support execution.
            pass
