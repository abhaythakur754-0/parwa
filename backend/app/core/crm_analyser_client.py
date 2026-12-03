"""
CRM Analyser Client — calls the external CRM Analyser service.

This REPLACES the old shallow CRM analyzer (crm_analyzer_service.py)
which only did 1 LLM call on Render. The external service does deep
analysis (25-30 LLM calls) on its own machine with its own NVIDIA key.

User request (2026-08-12): "remove that code of crm analyser and connect
with this. directly include this in your code dont use render or any
other stuff"

FLOW:
  1. Render collects tenant's tickets from DB
  2. Sends them to external CRM Analyser via POST /api/crm-analyser/analyze
  3. Polls GET /api/crm-analyser/analyze?id=<request_id> until completed
  4. Returns work_order: {integrations, agents, tools} to build

The external service uses NVIDIA llama-3.1-8b-instruct for analysis.
Render does NOT use its own LLM — just calls the API.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger("parwa.crm_analyser_client")

ANALYSIS_TICKET_LIMIT = 500
_EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_PHONE_PATTERN = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)")


def _redact_ticket_text(value: Any) -> str:
    """Remove common direct contact details before ticket text leaves PARWA."""
    text = str(value or "")
    text = _EMAIL_PATTERN.sub("[redacted-email]", text)
    return _PHONE_PATTERN.sub("[redacted-phone]", text)

# Configure CRM_ANALYSER_URL per environment. Never default to a preview service.
# The external analyser performs deep analysis; PARWA only sends a bounded
# tenant ticket snapshot over HTTPS.
DEFAULT_CRM_ANALYSER_URL = ""  # Never send customer tickets to a preview endpoint by default.


def get_crm_analyser_url() -> str:
    """Return an explicitly configured HTTPS CRM analyser endpoint.

    Customer ticket content must never be sent to a hardcoded preview/demo
    service. Production and staging deployments must configure their own
    secured analyser endpoint explicitly.
    """
    from urllib.parse import urlparse

    url = os.environ.get("CRM_ANALYSER_URL", DEFAULT_CRM_ANALYSER_URL).strip()
    if not url:
        logger.warning("CRM_ANALYSER_URL not set — CRM analysis is disabled")
        return ""

    parsed = urlparse(url)
    local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}
    if parsed.scheme != "https" and not local_http:
        logger.error("CRM_ANALYSER_URL must use HTTPS outside localhost")
        return ""
    if not parsed.hostname or parsed.username or parsed.password:
        logger.error("CRM_ANALYSER_URL is malformed")
        return ""
    return url.rstrip("/")


async def analyze_crm_external(
    tickets: List[Dict[str, Any]],
    company_name: str = "Unknown",
    poll_interval: float = 5.0,
    max_poll_attempts: int = 60,
) -> Dict[str, Any]:
    """Send tickets to external CRM Analyser and poll for results.

    Args:
        tickets: List of ticket dicts (subject, description, status, etc.)
        company_name: Name of the company being analyzed.
        poll_interval: How often to poll for status (seconds).
        max_poll_attempts: Max polling attempts before giving up.

    Returns:
        Work order dict with:
          - integrations_needed: full provider recommendations, including categories
            and reasons returned by the Analyzer
          - integrations: legacy work-order provider keys
          - agents: list of agent keys to build
          - tools: list of tool keys to create
          - tickets_scanned: total tickets analyzed
    """
    import httpx

    base_url = get_crm_analyser_url()
    if not base_url:
        return {
            "error": "CRM_ANALYSER_URL not configured with a secure HTTPS endpoint",
            "integrations": [],
            "integrations_needed": [],
            "agents": [],
            "tools": [],
            "tickets_scanned": 0,
        }

    api_key = os.environ.get("CRM_ANALYSER_API_KEY", "").strip()
    if not api_key:
        return {
            "error": "CRM_ANALYSER_API_KEY not configured; customer ticket data was not sent",
            "integrations": [],
            "integrations_needed": [],
            "agents": [],
            "tools": [],
            "tickets_scanned": 0,
        }
    auth_headers = {"Authorization": f"Bearer {api_key}"}

    # Build the CRMSnapshot (matching the format the service expects)
    snapshot = {
        "source": "upload",
        "company_name": company_name,
        "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "tickets": tickets,
        "contacts": [],
        "deals": [],
        "orders": [],
        "data_profile": {
            "total_tickets": len(tickets),
            "total_contacts": 0,
            "total_deals": 0,
            "total_orders": 0,
            "has_products": False,
            "has_shipping_addresses": False,
            "has_payment_data": False,
            "has_email_campaigns": False,
            "has_ticket_data": len(tickets) > 0,
            "industries_detected": [],
            "payment_methods_seen": [],
        },
        # Connection status belongs to PARWA, not the CRM Analyzer. The live
        # Analyzer currently requires this field in its snapshot contract, so
        # send an empty list and let PARWA join its own status after analysis.
        "connected_integrations": [],
    }

    logger.info(
        "crm_analyser_enqueue tickets=%d company=%s url=%s",
        len(tickets), company_name, base_url[:60],
    )

    # Step 1: Enqueue the analysis request
    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            r = await client.post(
                f"{base_url}/api/crm-analyser/analyze",
                json={"source": "upload", "data": snapshot},
                headers=auth_headers,
            )
            r.raise_for_status()
            enqueue_resp = r.json()
        except Exception as exc:
            logger.error("crm_analyser_enqueue_failed: %s", str(exc)[:200])
            return {
                "error": f"Failed to enqueue: {str(exc)[:100]}",
                "integrations": [],
                "integrations_needed": [],
                "agents": [],
                "tools": [],
                "tickets_scanned": len(tickets),
            }

    request_id = enqueue_resp.get("request_id")
    if not request_id:
        return {
            "error": "No request_id returned",
            "integrations": [],
            "integrations_needed": [],
            "agents": [],
            "tools": [],
            "tickets_scanned": len(tickets),
        }

    logger.info("crm_analyser_enqueued request_id=%s", request_id)

    # Step 2: Poll until completed
    async with httpx.AsyncClient(timeout=15.0) as client:
        for attempt in range(max_poll_attempts):
            await asyncio.sleep(poll_interval)

            try:
                r = await client.get(
                    f"{base_url}/api/crm-analyser/analyze",
                    params={"id": request_id},
                    headers=auth_headers,
                )
                r.raise_for_status()
                status_resp = r.json()
            except Exception as exc:
                logger.warning("crm_analyser_poll_failed attempt=%d: %s", attempt, str(exc)[:100])
                continue

            status = status_resp.get("status", {})
            state = status.get("status", "unknown")

            if state == "completed":
                result = status.get("result", {})
                work_order = result.get("work_order", {})
                logger.info(
                    "crm_analyser_completed tickets=%d integrations=%d agents=%d tools=%d",
                    result.get("tickets_scanned", 0),
                    len(work_order.get("integrations", [])),
                    len(work_order.get("agents", [])),
                    len(work_order.get("tools", [])),
                )
                return {
                    # Keep the rich recommendations: the key-only work order
                    # drops category, priority, business impact and connect guidance.
                    "integrations_needed": result.get("integrations_needed", []),
                    "integrations": work_order.get("integrations", []),
                    "agents": work_order.get("agents", []),
                    "tools": work_order.get("tools", []),
                    "tickets_scanned": result.get("tickets_scanned", len(tickets)),
                    "analysis_summary": result.get("analysis_summary", ""),
                    "catalogs": result.get("catalogs", []),
                    "superglue_reachable": result.get("superglue_reachable", False),
                    "full_result": result,
                }

            elif state == "failed":
                error = status.get("error_message", "Unknown error")
                logger.error("crm_analyser_failed: %s", error[:200])
                return {
                    "error": error,
                    "integrations": [],
                    "integrations_needed": [],
                    "agents": [],
                    "tools": [],
                    "tickets_scanned": len(tickets),
                }

            else:
                # Still processing
                batches = status.get("batches_done", 0)
                total = status.get("total_batches", 0)
                llm_calls = status.get("llm_calls_made", 0)
                logger.info(
                    "crm_analyser_processing attempt=%d batches=%d/%d llm_calls=%d",
                    attempt, batches, total, llm_calls,
                )

    # Timed out
    logger.warning("crm_analyser_timeout after %d attempts", max_poll_attempts)
    return {
        "error": f"Analysis timed out after {max_poll_attempts * poll_interval}s",
        "integrations": [],
        "integrations_needed": [],
        "agents": [],
        "tools": [],
        "tickets_scanned": len(tickets),
    }


def collect_tenant_tickets(db, company_id: str, days: int = 30) -> List[Dict[str, Any]]:
    """Build a bounded, contact-minimized ticket snapshot for CRM analysis."""
    from datetime import timedelta
    from database.models.tickets import Ticket, TicketMessage

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    tickets = (
        db.query(Ticket)
        .filter(
            Ticket.company_id == company_id,
            Ticket.created_at >= cutoff,
        )
        .order_by(Ticket.created_at.desc())
        .limit(ANALYSIS_TICKET_LIMIT)
        .all()
    )

    first_messages: Dict[str, Any] = {}
    ticket_ids = [ticket.id for ticket in tickets]
    if ticket_ids:
        messages = (
            db.query(TicketMessage)
            .filter(
                TicketMessage.ticket_id.in_(ticket_ids),
                TicketMessage.role == "customer",
            )
            .order_by(TicketMessage.ticket_id.asc(), TicketMessage.created_at.asc())
            .limit(ANALYSIS_TICKET_LIMIT * 10)
            .all()
        )
        for message in messages:
            first_messages.setdefault(str(message.ticket_id), message)

    result = []
    for ticket in tickets:
        first_message = first_messages.get(str(ticket.id))
        description = (first_message.content if first_message else "") or ticket.subject or ""
        result.append({
            "id": str(ticket.id),
            "subject": _redact_ticket_text(getattr(ticket, "subject", "") or "")[:300],
            "description": _redact_ticket_text(description)[:1000],
            "status": getattr(ticket, "status", "open") or "open",
            "priority": getattr(ticket, "priority", "medium") or "medium",
            "type": "problem",
            "tags": [],
            "created_at": ticket.created_at.isoformat() if ticket.created_at else "",
            "requester": {"name": "", "email": ""},
        })

    return result
