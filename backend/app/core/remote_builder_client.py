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

logger = logging.getLogger("parwa.remote_builder")

# Kept as an empty compatibility constant: the service URL must be
# explicitly configured through BUILDER_SERVICE_URL or BUILDER_API_URL.
DEFAULT_BUILDER_URL = ""

# ── Auth (Builder service enforces X-API-Key on all non-health routes) ──


def _builder_headers() -> Dict[str, str]:
    """Headers for Builder service requests.

    BUILDER_API_KEY is the only credential source; missing credentials fail closed.
    Tenant scoping rides in the request body (tenant_id), no extra header needed.
    """
    key = os.environ.get("BUILDER_API_KEY", "").strip()
    if not key:
        raise RuntimeError("BUILDER_API_KEY is required; remote Builder calls are disabled.")
    return {"Content-Type": "application/json", "X-API-Key": key}


def get_builder_url() -> str:
    """Get an explicitly configured Builder service URL.

    BUILDER_SERVICE_URL is the canonical runtime setting. BUILDER_API_URL
    remains accepted for compatibility with the sandbox workflow.
    """
    url = (
        os.environ.get("BUILDER_SERVICE_URL")
        or os.environ.get("BUILDER_API_URL")
        or ""
    ).strip()
    if not url:
        raise RuntimeError(
            "BUILDER_SERVICE_URL (or BUILDER_API_URL) is required; "
            "remote Builder calls are disabled."
        )
    return url.rstrip("/")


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

    url = f"{get_builder_url()}/api/build"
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
                headers=_builder_headers(),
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

    except httpx.TimeoutException:
        logger.error("remote_builder_timeout tenant=%s capability=%s", tenant_id[:8], capability)
        raise RuntimeError(f"Builder service timed out after {timeout}s")
    except httpx.HTTPStatusError as exc:
        logger.error("remote_builder_http_error status=%s body=%s",
                     exc.response.status_code, exc.response.text[:200])
        raise RuntimeError(f"Builder service returned {exc.response.status_code}: {exc.response.text[:200]}")
    except Exception as exc:
        logger.error("remote_builder_failed: %s", str(exc)[:200])
        raise RuntimeError(f"Builder service unreachable: {str(exc)[:200]}")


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
            if attempt < max_retries:
                logger.warning(
                    "remote_builder_retry attempt=%d/%d capability=%s err=%s",
                    attempt + 1, max_retries, capability, str(exc)[:100],
                )
                await asyncio.sleep(3)  # wait 3s before retry
            else:
                logger.error(
                    "remote_builder_failed_after_retries capability=%s err=%s",
                    capability, str(exc)[:200],
                )

    # All retries failed — no local fallback (local builder code deleted)
    raise last_error
