"""Privacy-safe Langfuse tracing helpers.

Tracing is optional and must never break customer support execution. This module
records static operation names and non-content metadata only; it never captures
customer prompts, replies, or tool payloads.
"""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from contextvars import ContextVar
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


_ACTIVE_OBSERVATION: ContextVar[_SafeObservation | None] = ContextVar(
    "shobh_active_langfuse_observation",
    default=None,
)


def record_generation_usage(
    *,
    model: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> None:
    """Attach provider-reported usage to the active generation without payloads."""
    observation = _ACTIVE_OBSERVATION.get()
    if observation is None:
        return

    usage: dict[str, int] = {}
    if isinstance(input_tokens, int) and input_tokens >= 0:
        usage["input"] = input_tokens
    if isinstance(output_tokens, int) and output_tokens >= 0:
        usage["output"] = output_tokens
    update: dict[str, Any] = {}
    if model:
        update["model"] = model
    if usage:
        update["usage_details"] = usage
    if update:
        observation.update(**update)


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

    token = _ACTIVE_OBSERVATION.set(span)
    try:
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
    finally:
        _ACTIVE_OBSERVATION.reset(token)
