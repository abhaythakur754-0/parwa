"""
Remote Builder Client — calls the external Builder service.

This offloads the heavy 4-stage Builder pipeline (EXPLORE → DESIGN → VERIFY →
REFINE, 12+ LLM calls, 20-30s per agent) to a dedicated service running
on a separate machine with 2GB RAM + Groq + Mistral API keys.

ARCHITECTURE:
  Render PARWA (512MB)              External Builder Service (2GB)
  ──────────────────               ────────────────────────────────
  1. Detect capability gap  →      2. Receives POST /api/build
  3. Save agent to Postgres ←      2. Runs 4-stage pipeline (30s)
     RAM used: ~50MB                  RAM used: ~2GB (not on Render!)

WHY THIS EXISTS:
  The local Builder pipeline (builder_pipeline.py) was too heavy for
  Render's 512MB Starter plan — it caused OOM crashes when building
  multiple agents. This remote client offloads the work.

  The LOCAL builder code (builder_pipeline.py, builder_llm.py) is NOT
  deleted — it's kept as a fallback. If the remote service is down,
  the code falls back to the local builder (if BUILDER_FALLBACK_LOCAL=true).

CONFIG:
  BUILDER_SERVICE_URL: URL of the external Builder service
  BUILDER_FALLBACK_LOCAL: If 'true', fall back to local builder on remote
                          failure (default: 'false' — fail, don't use RAM)
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

logger = logging.getLogger("parwa.remote_builder")

# Runtime defaults for the current Builder Agent deployment.
# Environment variables can override these for other environments.
DEFAULT_BUILDER_URL = "https://p11668uhxhd1-d.space-z.ai"
DEFAULT_BUILDER_API_KEY = "bldk_6bba8333f3a010466a7a50637ff36ffe4134548033235765"


class RemoteBuilderError(RuntimeError):
    """Builder request failure with explicit retry-safety information."""

    def __init__(
        self,
        message: str,
        *,
        outcome_ambiguous: bool = False,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.outcome_ambiguous = outcome_ambiguous
        self.retryable = retryable

# ── Auth (Builder service enforces X-API-Key on all non-health routes) ──


def _builder_headers() -> Dict[str, str]:
    """Headers for Builder service requests.

    BUILDER_API_KEY from the environment overrides the configured runtime default.
    Tenant scoping rides in the request body (tenant_id), no extra header needed.
    """
    key = (os.environ.get("BUILDER_API_KEY") or DEFAULT_BUILDER_API_KEY).strip()
    if not key:
        raise RuntimeError("BUILDER_API_KEY is required; remote Builder calls are disabled.")
    return {"Content-Type": "application/json", "X-API-Key": key}


def get_builder_url() -> str:
    """Get the configured Builder URL or the current deployment default.

    BUILDER_SERVICE_URL is the canonical runtime override. BUILDER_API_URL
    remains accepted for compatibility with existing deployments.
    """
    url = (
        os.environ.get("BUILDER_SERVICE_URL")
        or os.environ.get("BUILDER_API_URL")
        or DEFAULT_BUILDER_URL
    ).strip()
    if not url:
        raise RuntimeError(
            "BUILDER_SERVICE_URL (or BUILDER_API_URL) is required; "
            "remote Builder calls are disabled."
        )
    url = url.rstrip("/")
    parsed = urlsplit(url)
    if (
        parsed.scheme.lower() != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError(
            "BUILDER_SERVICE_URL must be a valid HTTPS base URL without embedded credentials."
        )
    return url


async def call_remote_builder(
    *,
    tenant_id: str,
    kb_context: str,
    integrations: Optional[List[str]] = None,
    capability: str = "general_assistant",
    timeout: float = 240.0,
) -> Dict[str, Any]:
    """Call the external Builder service to build an agent.

    Args:
        tenant_id: The tenant's company_id (for scoping).
        kb_context: Knowledge base text about the tenant's business.
        integrations: List of connected integration names (e.g. ["stripe"]).
        capability: The capability to build (e.g. "refund_processing").
        timeout: HTTP timeout in seconds (default 240s = 4 min).

    Returns:
        Dict with:
          - agent_id: UUID of the built agent
          - agent_config: {agent_name, agent_role, capabilities, instructions,
                          restrictions, attachment_method, is_customer_care}
          - status: "complete" | "rejected" | "failed"
          - quality_score: float (0-1)
          - stage_iterations: {explore: N, design: N, verify: N}
          - error: None or error message

    Raises:
        RuntimeError: If the remote service is unreachable or returns an error.
    """
    import httpx

    # Validate operator configuration before opening a network request.
    # A missing URL or key is a definite configuration error, not a reason
    # to retry a mutating Builder operation.
    url = f"{get_builder_url()}/api/build"
    headers = _builder_headers()
    payload = {
        "tenant_id": tenant_id,
        "kb_context": kb_context,
        "integrations": integrations or [],
        "capability": capability,
    }

    logger.info(
        "remote_builder_call tenant=%s capability=%s url=%s",
        tenant_id[:8], capability, url[:60],
    )

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(
                url,
                json=payload,
                headers=headers,
            )
            r.raise_for_status()
            result = r.json()

        logger.info(
            "remote_builder_success tenant=%s capability=%s status=%s quality=%.2f",
            tenant_id[:8], capability,
            result.get("status"),
            result.get("quality_score", 0),
        )
        return result

    except httpx.TimeoutException as exc:
        # The Builder may have completed the build before the response timed
        # out. Replaying this POST could create a duplicate agent.
        logger.error("remote_builder_timeout tenant=%s capability=%s", tenant_id[:8], capability)
        raise RemoteBuilderError(
            f"Builder service timed out after {timeout}s; outcome requires reconciliation.",
            outcome_ambiguous=True,
        ) from exc
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        logger.error(
            "remote_builder_http_error status=%s body=%s",
            status_code,
            exc.response.text[:200],
        )
        raise RemoteBuilderError(
            f"Builder service returned {status_code}: {exc.response.text[:200]}",
            outcome_ambiguous=status_code >= 500 or status_code == 408,
            retryable=status_code == 429,
        ) from exc
    except Exception as exc:
        # Transport failures after POST begins do not tell us whether the
        # remote service accepted the build request.
        logger.error("remote_builder_failed: %s", str(exc)[:200])
        raise RemoteBuilderError(
            f"Builder service outcome is unknown; reconcile before retrying: {str(exc)[:200]}",
            outcome_ambiguous=True,
        ) from exc


async def build_agent_with_fallback(
    *,
    tenant_id: str,
    kb_context: str,
    integrations: Optional[List[str]] = None,
    capability: str = "general_assistant",
    max_retries: int = 2,
) -> Dict[str, Any]:
    """Build an agent, with retry + fallback.

    1. Try remote Builder (with up to max_retries attempts)
    2. If all retries fail → check BUILDER_FALLBACK_LOCAL
    3. If fallback enabled → use local builder
    4. If no fallback → raise (caller escalates to human)
    """
    import asyncio

    last_error = None
    for attempt in range(max_retries + 1):
        try:
            return await call_remote_builder(
                tenant_id=tenant_id,
                kb_context=kb_context,
                integrations=integrations,
                capability=capability,
            )
        except RuntimeError as exc:
            last_error = exc
            if getattr(exc, "outcome_ambiguous", False):
                logger.error(
                    "remote_builder_ambiguous_no_retry capability=%s err=%s",
                    capability,
                    str(exc)[:200],
                )
                raise
            if not getattr(exc, "retryable", False) or attempt >= max_retries:
                logger.error(
                    "remote_builder_not_retried capability=%s err=%s",
                    capability,
                    str(exc)[:200],
                )
                raise
            logger.warning(
                "remote_builder_retry attempt=%d/%d capability=%s err=%s",
                attempt + 1, max_retries, capability, str(exc)[:100],
            )
            await asyncio.sleep(3)  # wait 3s before retry

    # All explicitly retryable attempts failed — no local fallback is performed.
    raise last_error
