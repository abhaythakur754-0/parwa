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


class _SafeObservation:
    """A failure-isolating proxy around a Langfuse observation."""

    def __init__(self, observation: Any) -> None:
        self._observation = observation

    def update(self, **kwargs: Any) -> None:
        try:
            self._observation.update(**kwargs)
        except Exception:
            # Export/metadata failures must never fail the customer operation.
            pass


@contextmanager
def safe_observation(
    name: str,
    metadata: dict[str, Any] | None = None,
    as_type: str = "span",
    model: str | None = None,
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

        observation_args: dict[str, Any] = {
            "as_type": as_type,
            "name": name,
            "metadata": metadata or {},
        }
        if model:
            observation_args["model"] = model
        manager = get_client().start_as_current_observation(**observation_args)
        span = _SafeObservation(manager.__enter__())
    except Exception:
        # Observability is best-effort; never block a customer ticket.
        yield None
        return

    try:
        yield span
    except BaseException as exc:
        expected_interrupt = type(exc).__name__ in ("GraphInterrupt", "GraphBubbleUp")
        try:
            span.update(
                level="WARNING" if expected_interrupt else "ERROR",
                status_message=(
                    "Operation paused for human input."
                    if expected_interrupt
                    else "Operation failed; inspect server logs."
                ),
                metadata={"outcome": "interrupted" if expected_interrupt else "error"},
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
            manager.__exit__(None, None, None)
        except Exception:
            # SDK export failures must not affect support execution.
            pass
