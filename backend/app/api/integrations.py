"""
PARWA Integrations Router

Endpoints for third-party integration management.

- GET  /api/integrations/catalog          — List catalog (with optional industry filter)
- GET  /api/integrations/available         — List available integration types (legacy)
- POST /api/integrations                   — Create a new integration
- GET  /api/integrations                   — List company integrations
- POST /api/integrations/{id}/test         — Test an existing integration
- DELETE /api/integrations/{id}            — Delete an integration

BC-001: All operations scoped to authenticated user's company_id.
"""

import uuid
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Literal

from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.integration_catalog import get_catalog, get_catalog_for_industry, get_integration_by_key, ParwaIndustry
from app.services.audit_service import log_audit, AuditAction, ActorType
from app.services.integration_service import IntegrationService
from database.base import get_db
from database.models.core import User
from database.models.integration import DBConnection, Integration
from app.services.integration_requirements import (normalize_requirements, enrich_requirements, is_integration_verified, integration_connection_state)

router = APIRouter(prefix="/api/integrations", tags=["Integrations"])


# ── Request Schemas ────────────────────────────────────────────────


class CreateIntegrationRequest(BaseModel):
    """Request to create a new integration."""

    integration_type: str = Field(..., description="Integration key from catalog, e.g. hubspot, shopify, slack")
    name: str = Field(..., min_length=1, max_length=100, description="Display name")
    config: Dict[str, Any] = Field(default_factory=dict, description="Integration config with credentials")
    validate_credentials: bool = Field(default=True, description="Whether to validate credentials before saving")


class UpdateIntegrationRequest(BaseModel):
    """Replacement credentials for an existing native provider connection."""

    config: Dict[str, Any] = Field(..., description="Replacement provider credentials")
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)


class IndustryChangeImpactRequest(BaseModel):
    """Request to check industry change impact."""
    new_industry: str = Field(..., description="New industry: saas, ecommerce, logistics, other")
    current_industry: str = Field(..., description="Current industry")


class IndustryChangeImpactResponse(BaseModel):
    """Response showing impact of industry change on integrations."""
    new_industry: str
    current_industry: str
    connected_integrations: List[Dict[str, Any]]
    still_recommended: List[str]
    no_longer_suggested: List[str]
    newly_suggested: List[str]
    message: str


class BackfillHistoryRequest(BaseModel):
    """Request to learn one batch of resolved CRM tickets into the AI wiki."""
    batch_size: int = Field(default=50, ge=1, le=100,
                            description="Tickets per batch (50-100 recommended)")


class IntegrationResponse(BaseModel):
    """Response with integration details."""

    id: str
    company_id: str
    type: str
    name: str
    status: str
    is_verified: bool = False
    config: Dict[str, Any]
    last_test_at: str | None = None
    last_test_result: str | None = None
    created_at: str


class TestIntegrationResponse(BaseModel):
    """Response after testing an integration."""

    integration_id: str
    success: bool
    message: str
    status: str
    tested_at: str


class MessageResponse(BaseModel):
    """Simple message response."""

    message: str


# ── Endpoints ──────────────────────────────────────────────────────


@router.get(
    "/catalog",
    response_model=List[Dict[str, Any]],
)
def get_integration_catalog(
    industry: Optional[str] = Query(None, description="Filter by industry: saas, ecommerce, logistics, other"),
) -> List[Dict[str, Any]]:
    """Return the unified integration catalog with optional industry filtering.

    Per GAP 3: Industry is a SUGGESTION filter, not a restriction.
    Per D3: 'other' shows ALL integrations.
    If no industry specified, returns the full catalog.
    """
    if industry:
        return get_catalog_for_industry(industry)
    return get_catalog()


@router.get(
    "/available",
    response_model=List[Dict[str, Any]],
)
def list_available_integrations() -> List[Dict[str, Any]]:
    """List all available integration types and their required fields.

    Legacy endpoint — prefer /catalog for full metadata.
    No authentication required (public info).
    """
    return get_catalog()


@router.post(
    "",
    response_model=IntegrationResponse,
    status_code=201,
)
def api_create_integration(
    body: CreateIntegrationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IntegrationResponse:
    """Create a new integration.

    F-030/F-031: Creates integration with credential validation.
    GAP 7 FIX: Credentials are validated before saving if validate=True.

    BC-001: Scoped to user's company_id.
    """
    service = IntegrationService(db)
    integration = service.create_integration(
        company_id=user.company_id,
        integration_type=body.integration_type,
        name=body.name,
        config=body.config,
        validate=body.validate_credentials,
    )

    # Phase 9: Audit log for integration connection
    try:
        log_audit(
            company_id=str(user.company_id),
            actor_id=str(user.id),
            actor_type=ActorType.USER.value,
            action=AuditAction.INTEGRATION_CALL.value,
            resource_type="integration",
            resource_id=integration.get("id"),
            new_value=f"Connected {body.integration_type}: {body.name}",
            db=db,
        )
    except Exception:
        pass  # BC-012: Audit logging must not break the main operation

    # Retry escalated tickets only after the provider credentials were
    # actually validated. A pending/unverified connection must not trigger
    # customer-facing side effects.
    if integration.get("status") in {"active", "verified"}:
        try:
            from app.services.auto_retry_service import retry_tickets_for_integration

            _definition = get_integration_by_key(body.integration_type)
            _category = _definition.category.value if _definition else ""
            retry_summary = retry_tickets_for_integration(
                db=db,
                company_id=str(user.company_id),
                integration_type=body.integration_type,
                category=_category,
            )
            if retry_summary.get("retried"):
                import logging

                logging.getLogger("parwa.api.integrations").info(
                    "integration_connect_auto_retry company=%s integration=%s retried=%d",
                    str(user.company_id)[:8], body.integration_type,
                    retry_summary["retried"],
                )
        except Exception:  # noqa: BLE001 — retry sweep must never break connect
            pass

    return IntegrationResponse(**{
        **integration,
        "is_verified": is_integration_verified(integration),
    })


@router.post(
    "/crm-history/backfill",
    response_model=Dict[str, Any],
)
def api_start_crm_history_backfill(
    body: BackfillHistoryRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Phase 2 — learn one batch of resolved tickets from CRM history.

    Distills how the team solved past tickets into AI-wiki patterns the
    pipeline recalls on the next similar ticket. Read-only toward the
    CRM; idempotent (already-learned tickets are skipped by a stable
    content hash).

    The batch runs in the background against its OWN DB session (this
    request's session closes with the response). Poll /crm-history/status
    for progress, then call again for the next batch while has_more.
    """
    from database.base import SessionLocal
    from app.services.crm_history_backfill import (
        get_backfill_state,
        run_backfill_batch,
    )

    company_id = str(user.company_id)
    check = get_backfill_state(db, company_id)
    if not check.get("supported"):
        return {
            "status": "unsupported",
            "provider": check.get("provider"),
            "reason": check.get("reason"),
            "fetched": 0, "learned": 0, "duplicates_skipped": 0,
            "has_more": False, "error": None,
        }

    # Snapshot pre-run state so the response can report per-batch numbers
    # even though the work happens after the response is sent.
    pre = check.get("state") or {}
    pre_learned = int(pre.get("patterns_learned", 0) or 0)
    pre_fetched = int(pre.get("tickets_fetched", 0) or 0)
    pre_skipped = int(pre.get("duplicates_skipped", 0) or 0)

    def _job() -> None:
        job_db = SessionLocal()
        try:
            run_backfill_batch(job_db, company_id, batch_size=body.batch_size if body else 50)
        finally:
            job_db.close()

    # Daemon thread (NOT BackgroundTasks): a plain def endpoint returns via
    # its Response without ever attaching a BackgroundTasks object, so the
    # task would silently never run. A daemon thread with its own session
    # is the reliable path; the in-service staleness guard prevents overlap.
    import threading

    threading.Thread(target=_job, name="crm-history-backfill", daemon=True).start()

    return {
        "status": "started",
        "provider": check.get("provider"),
        "reason": None,
        "batch_size": body.batch_size if body else 50,
        "fetched": None,
        "learned": None,
        "duplicates_skipped": None,
        "prior": {"fetched": pre_fetched, "learned": pre_learned,
                  "duplicates_skipped": pre_skipped},
        "has_more": None,
        "error": None,
    }


@router.get(
    "/crm-history/status",
    response_model=Dict[str, Any],
)
def api_crm_history_backfill_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Progress of the CRM-history backfill (Phase 2) for this tenant."""
    from app.services.crm_history_backfill import get_backfill_state

    check = get_backfill_state(db, str(user.company_id))
    return {
        "supported": check.get("supported", False),
        "provider": check.get("provider"),
        "reason": check.get("reason"),
        "state": check.get("state"),
    }


@router.get(
    "",
    response_model=List[IntegrationResponse],
)
def api_list_integrations(
    status: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[IntegrationResponse]:
    """List integrations for the authenticated user's company.

    BC-001: Scoped to user's company_id.
    Optional status filter: pending, active, error, disconnected.
    """
    service = IntegrationService(db)
    integrations = service.get_integrations(
        company_id=user.company_id,
        status=status,
    )

    return [
        IntegrationResponse(**{
            **integration,
            "is_verified": is_integration_verified(integration),
        })
        for integration in integrations
    ]


@router.patch(
    "/{integration_id}",
    response_model=IntegrationResponse,
)
def api_update_integration(
    integration_id: str,
    body: UpdateIntegrationRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IntegrationResponse:
    """Replace credentials on an existing native integration before re-testing."""
    integration = db.query(Integration).filter(
        Integration.id == integration_id,
        Integration.company_id == str(user.company_id),
    ).first()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")

    definition = get_integration_by_key(integration.integration_type)
    if not definition:
        raise HTTPException(status_code=422, detail="This connection cannot be updated through the native provider catalogue")
    missing_fields = [
        field.name for field in definition.auth_schema.fields
        if field.required and not str(body.config.get(field.name, "")).strip()
    ]
    if missing_fields:
        raise HTTPException(status_code=422, detail=f"Missing required fields: {', '.join(missing_fields)}")

    updates: Dict[str, Any] = {
        "credentials_encrypted": body.config,
        "status": "pending",
        "error_message": None,
    }
    if body.name is not None:
        updates["name"] = body.name
    service = IntegrationService(db)
    updated = service.update_integration(integration_id, str(user.company_id), updates)
    db.commit()
    return IntegrationResponse(**{
        **updated,
        "is_verified": is_integration_verified(updated),
    })


@router.post(
    "/{integration_id}/test",
    response_model=TestIntegrationResponse,
)
def api_test_integration(
    integration_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TestIntegrationResponse:
    """Test an existing integration's connectivity.

    GAP 7 FIX: Verifies credentials are still valid by making
    a test API call to the integration's service.

    BC-001: Scoped to user's company_id.
    """
    service = IntegrationService(db)
    result = service.test_integration(
        integration_id=integration_id,
        company_id=user.company_id,
    )

    return TestIntegrationResponse(**result)


@router.delete(
    "/{integration_id}",
    response_model=MessageResponse,
)
async def api_delete_integration(
    integration_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Disconnect first; hard deletion is allowed only after confirmed revocation."""
    result = await api_disconnect_integration(
        integration_id=integration_id,
        body=DisconnectIntegrationRequest(reason="user_action"),
        user=user,
        db=db,
    )
    if not result.get("success"):
        raise HTTPException(
            status_code=409,
            detail=result.get("error", "Integration could not be safely disconnected."),
        )

    # Superglue disconnect removes its Integration row after remote revoke.
    # A previously disconnected local row may still need final hard deletion.
    service = IntegrationService(db)
    if service.get_integration(integration_id, user.company_id):
        service.delete_integration(integration_id, user.company_id)
        db.commit()

    return MessageResponse(message="Integration disconnected and removed successfully.")

@router.post(
    "/industry-change-impact",
    response_model=IndustryChangeImpactResponse,
)
def api_industry_change_impact(
    body: IndustryChangeImpactRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IndustryChangeImpactResponse:
    """Check the impact of changing industry on existing integrations.

    Per GAP 10: Industry change NEVER disconnects integrations.
    Existing connections STAY connected. Only the suggestion filter changes.
    Clients can always connect tools outside their industry.

    Returns:
    - still_recommended: integrations that are suggested in BOTH industries
    - no_longer_suggested: connected integrations not in new industry's suggestions
    - newly_suggested: integrations newly suggested for the new industry
    """
    # Get suggested integration keys for both industries
    current_suggested = {i["key"] for i in get_catalog_for_industry(body.current_industry)}
    new_suggested = {i["key"] for i in get_catalog_for_industry(body.new_industry)}

    # Get currently connected integrations
    service = IntegrationService(db)
    connected = [
        integration
        for integration in service.get_integrations(company_id=user.company_id, active_only=True)
        if is_integration_verified(integration)
    ]
    connected_keys = {i["type"] for i in connected}

    # Categorize
    still_recommended = sorted(connected_keys & new_suggested)
    no_longer_suggested = sorted(connected_keys - new_suggested)
    newly_suggested = sorted((new_suggested - current_suggested) - connected_keys)

    # Build connected integration details
    connected_details = []
    for i in connected:
        catalog_entry = get_integration_by_key(i["type"])
        in_new_industry = i["type"] in new_suggested
        connected_details.append({
            "key": i["type"],
            "name": i["name"],
            "status": i["status"],
            "category": catalog_entry.category.value if catalog_entry else "custom",
            "in_new_industry_suggestions": in_new_industry,
        })

    # Build message
    if no_longer_suggested:
        msg = (
            f"You're changing from {body.current_industry} to {body.new_industry}. "
            f"{len(no_longer_suggested)} integration(s) will still work but are no longer suggested for {body.new_industry}. "
            f"Your tickets, knowledge base, and billing are NOT affected."
        )
    else:
        msg = (
            f"Changing from {body.current_industry} to {body.new_industry} will not affect any of your "
            f"connected integrations. {len(newly_suggested)} new integrations are suggested for {body.new_industry}."
        )

    return IndustryChangeImpactResponse(
        new_industry=body.new_industry,
        current_industry=body.current_industry,
        connected_integrations=connected_details,
        still_recommended=still_recommended,
        no_longer_suggested=no_longer_suggested,
        newly_suggested=newly_suggested,
        message=msg,
    )


# ── Phase 10: Integration Health & Disconnect Endpoints ───────────────


@router.get(
    "/health",
    response_model=Dict[str, Any],
)
def api_integration_health(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Get health status of all integrations for the company.

    Returns: circuit breaker states, rate limit usage, last test time,
    connected status for each integration.

    BC-001: Scoped to user's company_id.
    """
    result: Dict[str, Any] = {
        "company_id": user.company_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "integrations": {},
    }

    # Get connected integrations
    try:
        service = IntegrationService(db)
        integrations = service.get_integrations(company_id=user.company_id)
    except Exception:
        integrations = []

    # Get circuit breaker states
    cb_states = {}
    try:
        from app.core.parwa_core_bridge import get_parwa_circuit_breaker as get_circuit_breaker_manager
        cb_manager = get_circuit_breaker_manager()
        cb_states = cb_manager.get_all_states()
    except Exception:
        pass

    # Get rate limit status
    rate_limit_status = {}
    try:
        from app.core.integration_rate_limiter import get_integration_rate_limiter
        rate_limiter = get_integration_rate_limiter()
        rate_limit_status = rate_limiter.get_all_status(user.company_id)
    except Exception:
        pass

    # Get provider status from ExternalToolBus
    provider_status = {}
    try:
        from app.core.external_tool_bus import external_tool_bus
        provider_status = external_tool_bus.get_provider_status()
    except Exception:
        pass

    # Get disconnect handler status
    disconnect_handler = None
    try:
        from app.core.integration_disconnect_handler import get_integration_disconnect_handler
        disconnect_handler = get_integration_disconnect_handler()
    except Exception:
        pass

    # Build per-integration health
    for integration in integrations:
        intg_type = integration.get("type", "unknown")
        intg_id = integration.get("id", "")

        health_entry: Dict[str, Any] = {
            "id": intg_id,
            "type": intg_type,
            "name": integration.get("name", ""),
            "status": integration.get("status", "unknown"),
            "connected": is_integration_verified(integration),
            "last_test_at": integration.get("last_test_at"),
            "last_test_result": integration.get("last_test_result"),
        }

        # Circuit breaker state
        if intg_type in cb_states:
            health_entry["circuit_breaker"] = cb_states[intg_type]
        else:
            health_entry["circuit_breaker"] = {"state": "closed", "is_available": True}

        # Rate limit status
        if intg_type in rate_limit_status:
            health_entry["rate_limit"] = rate_limit_status[intg_type]
        else:
            health_entry["rate_limit"] = {"is_limited": False}

        test_success = integration.get("last_test_success")
        test_message = str(integration.get("last_test_result") or integration.get("error_message") or "").lower()
        auth_markers = (
            "401", "unauthorized", "unauthorised", "expired token",
            "token expired", "invalid token", "invalid credentials",
            "authentication failed", "not authorized",
        )
        current_status = health_entry["status"]
        if current_status in ("disconnect_pending", "revocation_failed", "disconnected"):
            authentication_state = "disabled"
        elif current_status == "pending_oauth" or any(marker in test_message for marker in auth_markers):
            authentication_state = "reauthorization_required"
        elif test_success is True:
            authentication_state = "verified_at_last_test"
        elif test_success is False:
            authentication_state = "failed_at_last_test"
        else:
            authentication_state = "unknown"
        health_entry["authentication_state"] = authentication_state
        health_entry["last_test_success"] = test_success
        health_entry["capabilities"] = {
            "connection": (
                "verified_at_last_test" if test_success is True
                else "failed_at_last_test" if test_success is False
                else "not_probed"
            ),
            # Credential/connectivity tests are not proof of a specific read or write operation.
            "read": "not_probed",
            "write": "not_probed",
        }
        breaker = health_entry["circuit_breaker"]
        breaker_state = breaker.get("state") if isinstance(breaker, dict) else None
        limited = health_entry["rate_limit"].get("is_limited") is True
        if (
            current_status in ("error", "pending_oauth", "disconnect_pending", "revocation_failed")
            or breaker_state == "open"
            or limited
        ):
            health_entry["health_state"] = "degraded"
        elif health_entry["connected"] and test_success is True:
            health_entry["health_state"] = "healthy_at_last_test"
        elif health_entry["connected"]:
            health_entry["health_state"] = "connected_not_probed"
        else:
            health_entry["health_state"] = "unknown"

        # Disconnect status
        if disconnect_handler:
            health_entry["connected"] = (
                health_entry["connected"]
                and disconnect_handler.is_integration_connected(user.company_id, intg_id)
            )
            disconnect_record = disconnect_handler.get_disconnect_status(
                user.company_id, intg_id,
            )
            if disconnect_record:
                health_entry["disconnect_record"] = disconnect_record
        if not health_entry["connected"] and current_status in ("active", "verified"):
            health_entry["authentication_state"] = "disabled"
            health_entry["health_state"] = "degraded"

        result["integrations"][intg_id] = health_entry

    # Add overall circuit breaker health summary
    try:
        from app.core.parwa_core_bridge import get_parwa_circuit_breaker as get_circuit_breaker_manager
        cb_manager = get_circuit_breaker_manager()
        result["circuit_breaker_health"] = cb_manager.get_health_summary()
    except Exception:
        result["circuit_breaker_health"] = {"status": "unknown"}

    # Database schema discovery is evidence of a successful read at discovery time,
    # not proof that every provider capability is currently available.
    db_connections = db.query(DBConnection).filter(
        DBConnection.company_id == str(user.company_id)
    ).all()
    result["database_connections"] = []
    for db_connection in db_connections:
        try:
            schema = json.loads(db_connection.schema_analysis or "{}")
        except (TypeError, ValueError):
            schema = {}
        analyzed_at = schema.get("analyzed_at")
        schema_age_seconds = None
        if isinstance(analyzed_at, str):
            try:
                analyzed_time = datetime.fromisoformat(analyzed_at.replace("Z", "+00:00"))
                if analyzed_time.tzinfo is None:
                    analyzed_time = analyzed_time.replace(tzinfo=timezone.utc)
                schema_age_seconds = max(0, int((datetime.now(timezone.utc) - analyzed_time).total_seconds()))
            except ValueError:
                pass
        result["database_connections"].append({
            "id": db_connection.id,
            "name": db_connection.name,
            "database_type": db_connection.db_type,
            "status": db_connection.status,
            "schema_version": schema.get("schema_version"),
            "schema_hash": schema.get("schema_hash"),
            "schema_analyzed_at": analyzed_at,
            "schema_changed_at": schema.get("schema_changed_at"),
            "schema_age_seconds": schema_age_seconds,
            "schema_freshness": "discovered" if analyzed_at else "not_discovered",
            "capabilities": {
                "read": "verified_at_discovery" if db_connection.status == "verified" and schema else "not_verified",
                "write": "unsupported_read_only" if db_connection.is_readonly else "not_probed",
            },
        })

    # Provider connection status is not a read/write capability probe.
    result["providers"] = provider_status
    return result


@router.get("/data-map", response_model=Dict[str, Any])
def api_business_data_map(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return a tenant-scoped, metadata-only map of discovered business entities."""
    from app.core.schema_metadata import build_business_data_map

    connections = db.query(DBConnection).filter(
        DBConnection.company_id == str(user.company_id)
    ).all()
    return {
        "company_id": str(user.company_id),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        **build_business_data_map([
            {
                "id": connection.id,
                "name": connection.name,
                "integration_type": connection.db_type,
                "status": connection.status,
                "is_readonly": connection.is_readonly,
                "schema_analysis": connection.schema_analysis,
            }
            for connection in connections
        ]),
    }


class DisconnectIntegrationRequest(BaseModel):
    """Request to disconnect an integration with cleanup."""
    reason: str = Field(default="user_action", description="Disconnect reason: user_action, provider_error, maintenance")


@router.post(
    "/{integration_id}/disconnect",
    response_model=Dict[str, Any],
)
async def api_disconnect_integration(
    integration_id: str,
    body: DisconnectIntegrationRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Disable an integration immediately and report only verified revocation."""
    service = IntegrationService(db)
    integration = service.begin_disconnect(integration_id, str(user.company_id))
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")

    if integration.get("already_disconnected"):
        IntegrationService.set_database_connection_status(
            db, str(user.company_id), integration["name"], "disconnected"
        )
        db.commit()
        return {
            "company_id": str(user.company_id),
            "integration_id": integration_id,
            "success": True,
            "status": "disconnected",
            "already_disconnected": True,
            "cleanup_steps": [],
        }

    # Hide cached database metadata from pipeline context before remote provider I/O.
    IntegrationService.set_database_connection_status(
        db, str(user.company_id), integration["name"], "disconnect_pending"
    )
    # Commit the deny-by-default state before running cleanup or provider I/O.
    db.commit()
    reason = body.reason if body else "user_action"
    result: Dict[str, Any]

    if integration.get("is_superglue_managed"):
        # Reuse the existing Superglue tenant-scoped revocation path. It now
        # persists disconnect_pending before remote work and only removes the
        # local connection after provider revocation and local cleanup succeed.
        try:
            from app.api.superglue_systems import _revoke_tenant_integration

            remote_result = await _revoke_tenant_integration(
                system_id=integration["type"],
                user=user,
                db=db,
                preserve_integration=True,
            )
            result = {
                "company_id": str(user.company_id),
                "integration_id": integration_id,
                "integration_name": integration["type"],
                "success": bool(remote_result.get("success")),
                "status": "disconnected" if remote_result.get("success") else "revocation_failed",
                "cleanup_steps": remote_result.get("cleanup_steps", []),
            }
        except Exception:
            service.mark_disconnect_failed(
                integration_id, str(user.company_id),
                "Provider revocation or local cleanup failed; the connection remains disabled.",
            )
            IntegrationService.set_database_connection_status(
                db, str(user.company_id), integration["name"], "revocation_failed"
            )
            db.commit()
            result = {
                "company_id": str(user.company_id),
                "integration_id": integration_id,
                "integration_name": integration["type"],
                "success": False,
                "status": "revocation_failed",
                "error_code": "REVOCATION_OR_CLEANUP_FAILED",
                "error": "Provider revocation or local cleanup failed; retry after checking the integration service.",
                "cleanup_steps": [],
            }
    else:
        # Direct catalogue integrations do not have a provider-neutral revoke
        # API yet. Disable local use, perform PARWA cleanup, and report the
        # missing remote-revocation capability honestly instead of saying done.
        try:
            from app.core.integration_disconnect_handler import get_integration_disconnect_handler

            cleanup = get_integration_disconnect_handler().disconnect_integration(
                company_id=str(user.company_id),
                integration_id=integration_id,
                integration_name=integration["type"],
                reason=reason,
            )
        except Exception:
            cleanup = {"success": False, "cleanup_steps": []}

        error = (
            "Local use is disabled, but automated provider revocation is not supported "
            "for this connection. Revoke its credential with the provider before deleting it."
        )
        service.mark_disconnect_failed(integration_id, str(user.company_id), error)
        IntegrationService.set_database_connection_status(
            db, str(user.company_id), integration["name"], "revocation_failed"
        )
        db.commit()
        result = {
            "company_id": str(user.company_id),
            "integration_id": integration_id,
            "integration_name": integration["type"],
            "success": False,
            "status": "revocation_failed",
            "error_code": "REMOTE_REVOCATION_UNSUPPORTED",
            "error": error,
            "local_access_disabled": True,
            "cleanup_steps": cleanup.get("cleanup_steps", []),
        }

    # Invalidate tenant cache whether revocation succeeded or failed. A pending
    # or failed connection must never continue serving cached provider data.
    try:
        from app.services.integration_cache_service import IntegrationCacheService

        cache_svc = IntegrationCacheService(company_id=user.company_id)
        await cache_svc.invalidate_on_disconnect(integration["type"])
    except Exception:
        pass

    try:
        log_audit(
            company_id=str(user.company_id),
            actor_id=str(user.id),
            actor_type=ActorType.USER.value,
            action=AuditAction.INTEGRATION_DISCONNECT.value,
            resource_type="integration",
            resource_id=integration_id,
            new_value=(
                f"{result.get('status')}: {integration['type']}: {reason}"
            ),
            db=db,
        )
    except Exception:
        pass

    return result


# ── Custom Connector Endpoints (Tier 3 + Tier 2) ────────────────────


class CreateCustomConnectorRequest(BaseModel):
    """Request to create a custom REST connector (Tier 3)."""
    name: str = Field(..., min_length=1, max_length=100, description="Connector display name")
    base_url: str = Field(..., description="Base URL for API calls")
    auth_type: str = Field(..., description="Auth type: bearer, api_key_header, api_key_query, basic_auth, oauth2")
    auth_config: Dict[str, Any] = Field(default_factory=dict, description="Auth credentials")
    actions: List[Dict[str, Any]] = Field(..., min_length=1, description="Action definitions")
    description: str = Field(default="", description="Connector description")
    test_endpoint: str = Field(default="", description="Override test endpoint")


class UpdateCustomConnectorRequest(BaseModel):
    """Request to update a custom REST connector."""
    name: str | None = None
    base_url: str | None = None
    auth_type: str | None = None
    auth_config: Dict[str, Any] | None = None
    actions: List[Dict[str, Any]] | None = None


class ImportOpenAPIRequest(BaseModel):
    """Request to import an OpenAPI spec (Tier 2)."""
    url: str | None = Field(None, description="URL to the OpenAPI spec")
    file_content: str | None = Field(None, description="Raw file content (JSON or YAML)")
    filename: str = Field(default="", description="Original filename for context")
    name: str | None = Field(None, description="Override integration name")
    base_url: str | None = Field(None, description="Override base URL")
    auth_type: str | None = Field(None, description="Override auth type")
    auth_config: Dict[str, Any] = Field(default_factory=dict, description="Auth credentials")
    actions: List[Dict[str, Any]] | None = Field(None, description="Override actions (edit after import)")


@router.post(
    "/custom/connector",
    response_model=Dict[str, Any],
    status_code=201,
)
def api_create_custom_connector(
    body: CreateCustomConnectorRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Create a custom REST connector (Tier 3).

    Per D4: PARWA and PARWA High only.
    Per GAP 4: Custom API add-on = $49/month.
    Per D13: No per-action or per-call charges.

    BC-001: Scoped to user's company_id.
    """
    from app.services.custom_connector_service import CustomConnectorService

    service = CustomConnectorService(db)
    result = service.create_connector(
        company_id=user.company_id,
        name=body.name,
        base_url=body.base_url,
        auth_type=body.auth_type,
        auth_config=body.auth_config,
        actions=body.actions,
        description=body.description,
        source="custom",
        test_endpoint=body.test_endpoint,
    )
    return result


@router.get(
    "/custom/connectors",
    response_model=List[Dict[str, Any]],
)
def api_list_custom_connectors(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """List all custom connectors for the authenticated user's company.

    BC-001: Scoped to user's company_id.
    """
    from app.services.custom_connector_service import CustomConnectorService

    service = CustomConnectorService(db)
    return service.get_connectors(company_id=user.company_id)


@router.get(
    "/custom/connectors/{connector_id}",
    response_model=Dict[str, Any],
)
def api_get_custom_connector(
    connector_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Get a single custom connector by ID.

    BC-001: Scoped to user's company_id.
    """
    from app.services.custom_connector_service import CustomConnectorService

    service = CustomConnectorService(db)
    result = service.get_connector(connector_id=connector_id, company_id=user.company_id)
    if not result:
        from app.exceptions import NotFoundError
        raise NotFoundError(message="Connector not found")
    return result


@router.put(
    "/custom/connectors/{connector_id}",
    response_model=Dict[str, Any],
)
def api_update_custom_connector(
    connector_id: str,
    body: UpdateCustomConnectorRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Update a custom connector's configuration.

    BC-001: Scoped to user's company_id.
    """
    from app.services.custom_connector_service import CustomConnectorService

    service = CustomConnectorService(db)
    updates = {k: v for k, v in body.dict().items() if v is not None}
    return service.update_connector(
        connector_id=connector_id,
        company_id=user.company_id,
        updates=updates,
    )


@router.delete(
    "/custom/connectors/{connector_id}",
    response_model=MessageResponse,
)
def api_delete_custom_connector(
    connector_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete a custom connector.

    BC-001: Scoped to user's company_id.
    """
    from app.services.custom_connector_service import CustomConnectorService

    service = CustomConnectorService(db)
    service.delete_connector(connector_id=connector_id, company_id=user.company_id)
    return MessageResponse(message="Custom connector deleted successfully.")


@router.post(
    "/custom/connectors/{connector_id}/test",
    response_model=Dict[str, Any],
)
def api_test_custom_connector(
    connector_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Test a custom connector's connectivity.

    BC-001: Scoped to user's company_id.
    """
    from app.services.custom_connector_service import CustomConnectorService

    service = CustomConnectorService(db)
    return service.test_connector(connector_id=connector_id, company_id=user.company_id)


@router.post(
    "/openapi-import",
    response_model=Dict[str, Any],
)
def api_import_openapi(
    body: ImportOpenAPIRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Import an OpenAPI/Swagger spec and auto-generate a connector (Tier 2).

    Per D4: PARWA High only.
    Per GAP 5: Max 100 endpoints per spec. Skip deprecated endpoints.

    BC-001: Scoped to user's company_id.

    Two modes:
    1. Provide URL → backend fetches and parses spec
    2. Provide file_content → backend parses directly

    Returns the parsed spec with auto-generated actions.
    Client reviews, then saves via /custom/connector with source=openapi_import.
    """
    from app.services.openapi_importer_service import OpenAPIImporterService

    importer = OpenAPIImporterService()

    # Parse the spec
    if body.url:
        parsed = importer.import_from_url(body.url)
    elif body.file_content:
        parsed = importer.import_from_content(body.file_content, body.filename)
    else:
        raise ValidationError(
            message="Either 'url' or 'file_content' must be provided",
            details={},
        )

    # Apply overrides from client
    if body.name:
        parsed["name"] = body.name
    if body.base_url:
        parsed["base_url"] = body.base_url
    if body.auth_type:
        parsed["auth_type"] = body.auth_type
    if body.actions is not None:
        parsed["actions"] = body.actions

    # If auth_config provided, include it for the save step
    if body.auth_config:
        parsed["auth_config"] = body.auth_config
    else:
        parsed["auth_config"] = {}

    return parsed


@router.post(
    "/openapi-import/save",
    response_model=Dict[str, Any],
    status_code=201,
)
def api_save_openapi_import(
    body: Dict[str, Any],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Save an OpenAPI import as a custom connector.

    After the client reviews and edits the parsed spec from /openapi-import,
    they send the final version here to create the connector.

    BC-001: Scoped to user's company_id.
    """
    from app.services.custom_connector_service import CustomConnectorService

    service = CustomConnectorService(db)
    return service.create_connector(
        company_id=user.company_id,
        name=body.get("name", "Imported API"),
        base_url=body.get("base_url", ""),
        auth_type=body.get("auth_type", "bearer"),
        auth_config=body.get("auth_config", {}),
        actions=body.get("actions", []),
        description=body.get("description", ""),
        source="openapi_import",
        test_endpoint=body.get("test_endpoint", ""),
    )


# ── Outbound Webhook Endpoints (Phase 6) ────────────────────────────


class CreateOutboundWebhookRequest(BaseModel):
    """Request to register an outbound webhook endpoint."""
    url: str = Field(..., min_length=1, max_length=2048, description="Webhook URL to receive events")
    events: List[str] = Field(..., min_length=1, description="Event types to subscribe to")
    description: str = Field(default="", max_length=255, description="Optional description")


class UpdateOutboundWebhookRequest(BaseModel):
    """Request to update an outbound webhook."""
    url: str | None = None
    events: List[str] | None = None
    active: bool | None = None
    description: str | None = None


class OutboundWebhookResponse(BaseModel):
    """Response for an outbound webhook."""
    id: str
    url: str
    events: List[str]
    secret: str | None = None
    active: bool
    last_triggered_at: str | None = None
    failure_count: int = 0
    description: str | None = None
    created_at: str


@router.get(
    "/webhooks",
    response_model=List[OutboundWebhookResponse],
)
def api_list_outbound_webhooks(
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> List[OutboundWebhookResponse]:
    """List all outbound webhooks for the authenticated user's company.

    BC-001: Scoped to user's company_id.
    """
    from database.models.outbound_webhook import OutboundWebhook

    webhooks = (
        db.query(OutboundWebhook)
        .filter(OutboundWebhook.company_id == user.company_id)
        .order_by(OutboundWebhook.created_at.desc())
        .all()
    )

    return [
        OutboundWebhookResponse(
            id=wh.id,
            url=wh.url,
            events=wh.events or [],
            secret=None,
            active=wh.active,
            last_triggered_at=wh.last_triggered_at.isoformat() if wh.last_triggered_at else None,
            failure_count=wh.failure_count,
            description=wh.description,
            created_at=wh.created_at.isoformat() if wh.created_at else "",
        )
        for wh in webhooks
    ]


@router.post(
    "/webhooks",
    response_model=OutboundWebhookResponse,
    status_code=201,
)
def api_create_outbound_webhook(
    body: CreateOutboundWebhookRequest,
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> OutboundWebhookResponse:
    """Register a new outbound webhook endpoint.

    Per Phase 6: Client configures webhook URL + events.
    The system sends HTTP POST with HMAC signature when events fire.
    BC-001: Scoped to user's company_id.
    BC-003: HMAC signing secret auto-generated.
    """
    from database.models.outbound_webhook import OutboundWebhook
    from app.security.outbound_url import validate_public_https_url

    try:
        safe_url = validate_public_https_url(body.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    # Validate event types
    valid_events = set(OutboundWebhook.VALID_EVENTS)
    invalid_events = set(body.events) - valid_events
    if invalid_events:
        from app.exceptions import ValidationError
        raise ValidationError(
            message=f"Invalid event types: {', '.join(invalid_events)}",
            details={"valid_events": OutboundWebhook.VALID_EVENTS},
        )

    webhook = OutboundWebhook(
        company_id=user.company_id,
        url=safe_url,
        events=body.events,
        description=body.description,
    )
    db.add(webhook)
    db.commit()
    db.refresh(webhook)

    # Register webhook with third-party providers if applicable
    _register_webhook_with_providers(webhook, user.company_id, db)

    return OutboundWebhookResponse(
        id=webhook.id,
        url=webhook.url,
        events=webhook.events or [],
        secret=webhook.secret,
        active=webhook.active,
        last_triggered_at=None,
        failure_count=0,
        description=webhook.description,
        created_at=webhook.created_at.isoformat() if webhook.created_at else "",
    )


@router.delete(
    "/webhooks/{webhook_id}",
    response_model=MessageResponse,
)
def api_delete_outbound_webhook(
    webhook_id: str,
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete an outbound webhook.

    BC-001: Scoped to user's company_id.
    """
    from database.models.outbound_webhook import OutboundWebhook

    webhook = (
        db.query(OutboundWebhook)
        .filter(
            OutboundWebhook.id == webhook_id,
            OutboundWebhook.company_id == user.company_id,
        )
        .first()
    )
    if not webhook:
        from app.exceptions import NotFoundError
        raise NotFoundError(message="Webhook not found")

    db.delete(webhook)
    db.commit()
    return MessageResponse(message="Webhook deleted successfully.")


@router.post(
    "/webhooks/{webhook_id}/test",
    response_model=Dict[str, Any],
)
def api_test_outbound_webhook(
    webhook_id: str,
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Send a test event to an outbound webhook endpoint.

    Per Phase 6: Verifies the endpoint is reachable and accepts payloads.
    Sends a ping event with HMAC signature.
    BC-001: Scoped to user's company_id.
    """
    import hmac
    import hashlib
    import json as json_lib
    from database.models.outbound_webhook import OutboundWebhook
    from app.security.outbound_url import (
        post_public_https_url,
        validate_public_https_url,
    )

    webhook = (
        db.query(OutboundWebhook)
        .filter(
            OutboundWebhook.id == webhook_id,
            OutboundWebhook.company_id == user.company_id,
        )
        .first()
    )
    if not webhook:
        from app.exceptions import NotFoundError
        raise NotFoundError(message="Webhook not found")

    try:
        safe_url = validate_public_https_url(webhook.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    # Build test payload
    test_payload = {
        "event": "webhook.test",
        "webhook_id": webhook.id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": {
            "message": "This is a test event from PARWA",
            "company_id": user.company_id,
        },
    }

    payload_str = json_lib.dumps(test_payload, separators=(",", ":"))
    signature = hmac.new(
        webhook.secret.encode("utf-8"),
        payload_str.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    headers = {
        "Content-Type": "application/json",
        "X-Parwa-Signature": f"sha256={signature}",
        "X-Parwa-Event": "webhook.test",
        "X-Parwa-Delivery": str(uuid.uuid4()),
    }

    try:
        status_code, _response_body = post_public_https_url(
            safe_url,
            payload_str,
            headers,
            timeout=10.0,
        )
        success = 200 <= status_code < 300
        result = {
            "success": success,
            "status_code": status_code,
            "message": "Test event delivered successfully" if success else f"Endpoint returned {status_code}",
            "webhook_id": webhook.id,
        }
    except Exception as e:
        result = {
            "success": False,
            "status_code": 0,
            "message": f"Failed to reach endpoint: {str(e)[:200]}",
            "webhook_id": webhook.id,
        }

    # Update failure count if needed
    if not result["success"]:
        webhook.failure_count = (webhook.failure_count or 0) + 1
        webhook.last_error = result["message"][:500]
        db.commit()

    return result


def _register_webhook_with_providers(webhook, company_id: str, db: Session) -> None:
    """Register the webhook URL with third-party providers.

    Per Phase 6: When client connects a tool, Parwa registers the webhook
    URL with that provider so Parwa receives real-time events.

    This is a best-effort operation — if registration fails, the webhook
    still works for PARWA-originated events. Provider registration enables
    incoming events from the third party.
    """
    import logging
    logger = logging.getLogger("parwa.webhooks.registration")

    # Get connected integrations for this company
    try:
        service = IntegrationService(db)
        integrations = service.get_integrations(company_id=company_id, active_only=True)
    except Exception:
        integrations = []

    for integration in integrations:
        integration_type = integration.get("type", "")
        try:
            if integration_type == "shopify":
                # Shopify webhook registration
                _register_shopify_webhook(webhook, integration)
            elif integration_type in ("hubspot", "salesforce"):
                # CRM webhook registration (contact.created, deal.updated)
                _register_crm_webhook(webhook, integration)
            # Other providers can be added here
        except Exception as e:
            logger.warning(
                f"Failed to register webhook with {integration_type}: {e}",
                extra={"webhook_id": webhook.id, "integration_type": integration_type},
            )


def _register_shopify_webhook(webhook, integration) -> None:
    """Register webhook URL with Shopify for order events."""
    import json
    from app.security.outbound_url import (
        request_public_https_url,
        validate_public_https_url,
    )

    config = integration.get("config", {})
    shop_domain = config.get("shop_domain", "")
    access_token = config.get("access_token", "")
    if not shop_domain or not access_token:
        return

    # Shopify will call this address later, so reject private or non-HTTPS
    # callback destinations before registering them with the provider.
    callback_url = validate_public_https_url(webhook.url)

    # Map PARWA events to Shopify webhook topics
    event_mapping = {
        "ticket.created": "orders/create",
        "ticket.resolved": "orders/fulfilled",
        "integration.error": "app/uninstalled",
    }

    shopify_url = f"https://{shop_domain}/admin/api/2024-01/webhooks.json"
    for parwa_event in (webhook.events or []):
        shopify_topic = event_mapping.get(parwa_event)
        if not shopify_topic:
            continue
        try:
            request_public_https_url(
                "POST",
                shopify_url,
                headers={
                    "X-Shopify-Access-Token": access_token,
                    "Content-Type": "application/json",
                },
                payload=json.dumps({
                    "webhook": {
                        "topic": shopify_topic,
                        "address": callback_url,
                        "format": "json",
                    }
                }),
                timeout=10.0,
            )
        except Exception:
            pass  # Best-effort


def _register_crm_webhook(webhook, integration) -> None:
    """Register webhook URL with CRM providers (HubSpot/Salesforce)."""
    # CRM webhook registration requires OAuth and specific API calls
    # This is a placeholder that logs the registration attempt
    import logging
    logger = logging.getLogger("parwa.webhooks.crm_registration")
    logger.info(
        f"CRM webhook registration requested for {integration.get('type', 'unknown')}",
        extra={"webhook_id": webhook.id, "integration_type": integration.get("type")},
    )


# ── CRM Analysis Endpoint ─────────────────────────────────────────────


class AnalyzeIntegrationsResponse(BaseModel):
    """Response from CRM analysis with recommendations."""

    company_id: str
    analyzed_at: str
    connected_integrations: List[Dict[str, Any]]
    data_profile: Dict[str, Any]
    detected_gaps: List[Dict[str, Any]]
    recommendations: List[Dict[str, Any]]
    recommended_agents: List[Dict[str, Any]] = Field(default_factory=list)
    analysis_id: Optional[str] = None
    analysis_summary: str
    integration_requirements: List[Dict[str, Any]] = Field(default_factory=list)


@router.post(
    "/analyze",
    response_model=AnalyzeIntegrationsResponse,
)
async def api_analyze_integrations(
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> AnalyzeIntegrationsResponse:
    """Analyze the available customer-support data and recommend relevant integrations.

    PARWA gathers the available tenant ticket snapshot and sends it to the
    external CRM Analyzer. The Analyzer receives no PARWA connection inventory.
    PARWA joins its own verified connection statuses only after analysis.

    Business Impact:
    - Reduces user confusion about which integrations to connect
    - Increases activation rate (more integrations = more value locked in)
    - Personalized suggestions based on actual data patterns

    BC-001: Scoped to authenticated user's company_id.
    """
    # ── EXTERNAL CRM ANALYSER (not local code) ──
    from app.core.crm_analyser_client import (
        analyze_crm_external,
        collect_tenant_tickets,
        get_crm_analyser_url,
    )

    analyser_url = get_crm_analyser_url()

    # Connection state belongs to PARWA. The CRM Analyzer receives no tenant
    # connection inventory; it analyses the CRM data and returns provider needs.
    # PARWA joins its own connection status only after the final result arrives.
    if analyser_url:
        tickets = collect_tenant_tickets(db, str(user.company_id), days=30)
        result = await analyze_crm_external(
            tickets=tickets,
            company_name=getattr(user, "company_name", "Unknown"),
        )
    else:
        result = {
            "error": "CRM analyser not configured with a secure HTTPS endpoint and API key",
            "integrations": [],
            "integrations_needed": [],
            "agents": [],
            "tools": [],
            "tickets_scanned": 0,
        }

    # A queued, failed, timed-out, or malformed Analyzer response is not a
    # completed requirements analysis. Do not persist a starter fallback as
    # if it were the external service's final work order.
    if result.get("error") or not isinstance(result.get("full_result"), dict):
        raise HTTPException(
            status_code=503,
            detail="CRM Analyser has not returned a final completed result. Retry analysis before selecting integrations.",
        )

    from database.models.integration import Integration

    try:
        integration_rows = db.query(Integration).filter(
            Integration.company_id == str(user.company_id),
        ).all()
    except Exception as exc:
        import logging
        logging.getLogger("parwa.integrations").warning(
            "Failed to load PARWA integration status after CRM analysis: %s",
            str(exc)[:200],
        )
        integration_rows = []

    def _system_id(name: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", str(name).strip().lower()).strip("-")
        aliases = {
            "postgresql": "postgres",
            "postgres-db": "postgres",
            "mongo-db": "mongodb",
            "google-mail": "gmail",
            "google-workspace-mail": "gmail",
            "google-analytics": "google_analytics",
        }
        return aliases.get(slug, slug.replace("-", "_"))

    connected_by_key = {
        _system_id(row.integration_type): row
        for row in integration_rows
        if row.integration_type
    }

    def _category_key(value: Any, fallback: str = "custom") -> str:
        raw = str(value or fallback).strip().lower().replace("&", "and")
        normalized = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
        aliases = {
            "e_commerce": "ecommerce",
            "customer_support": "helpdesk",
            "support": "helpdesk",
            "email": "marketing",
            "email_marketing": "marketing",
            "messaging": "communication",
            "voice": "communication",
            "database": "productivity",
            "data_warehouse": "analytics",
            "dev_tools": "dev_tools",
            "project_management": "dev_tools",
        }
        return aliases.get(normalized, normalized)

    from app.api.superglue_systems import POPULAR_SYSTEMS, SUPPORTED_DATABASE_TYPES
    popular_systems = {item["id"]: item for item in POPULAR_SYSTEMS}
    full_result = result.get("full_result") or {}
    analyser_recommendations = (
        result.get("integration_recommendations")
        or full_result.get("integration_recommendations")
        or result.get("integrations_needed")
        or full_result.get("integrations_needed")
        or result.get("integrations", [])
    )
    analyser_catalogs = result.get("catalogs") or full_result.get("catalogs") or []
    superglue_catalogs = {
        _system_id(item.get("integration_key") or item.get("system_id") or item.get("name")): item
        for item in analyser_catalogs
        if isinstance(item, dict)
    }

    recommendations = []
    for item in analyser_recommendations:
        if isinstance(item, dict):
            raw_name = item.get("name") or item.get("system_id") or item.get("key") or item.get("integration_key")
            raw_system_id = item.get("integration_key") or item.get("system_id") or item.get("key")
        else:
            raw_name = str(item)
            raw_system_id = None
        raw_category = str(item.get("category") or "").strip().lower() if isinstance(item, dict) else ""
        generic_custom = (
            not raw_name
            and raw_category in {"custom", "custom_integration"}
        )
        if generic_custom:
            # The analyser has identified a need for a custom source but has
            # not identified a vendor. Route the customer to PARWA's existing
            # Superglue custom-provider form instead of dropping the gap.
            raw_name = "Custom integration"
            raw_system_id = "custom"
        if not raw_name:
            continue

        system_id = _system_id(str(raw_system_id or raw_name))
        catalog_entry = get_integration_by_key(system_id)
        superglue_key = system_id.replace("_", "-")
        superglue_entry = popular_systems.get(system_id) or popular_systems.get(superglue_key, {})
        superglue_catalog = superglue_catalogs.get(system_id) or superglue_catalogs.get(superglue_key, {})
        connection = connected_by_key.get(system_id)
        is_connected = is_integration_verified(connection)
        connection_state = integration_connection_state(connection)

        display_name = (
            catalog_entry.name if catalog_entry
            else superglue_entry.get("name")
            or str(raw_name).replace("-", " ").replace("_", " ").title()
        )
        category = _category_key(
            item.get("category") if isinstance(item, dict) else None,
            catalog_entry.category.value if catalog_entry else superglue_entry.get("category", "custom"),
        )
        db_type = superglue_entry.get("db_type") or {
            "postgres": "postgresql", "supabase-db": "postgresql", "mysql": "mysql",
            "mongodb": "mongodb", "snowflake": "snowflake", "bigquery": "bigquery",
        }.get(system_id)
        auth_type = str(superglue_entry.get("auth_type") or superglue_catalog.get("auth_type") or "").lower()
        native_auth = getattr(getattr(getattr(catalog_entry, "auth_schema", None), "auth_type", None), "value", "")
        native_supported = bool(catalog_entry and native_auth != "oauth2")
        if superglue_entry:
            superglue_supported = (
                auth_type != "oauth"
                and (auth_type != "database" or str(db_type or "").lower() in SUPPORTED_DATABASE_TYPES)
            )
        else:
            # Unknown providers use the custom REST path only when the Analyser
            # catalogue confirms availability and the auth mode is supported.
            superglue_supported = (
                superglue_catalog.get("available") is True
                and auth_type != "oauth"
                and (not db_type or str(db_type).lower() in SUPPORTED_DATABASE_TYPES)
            )
        connection_method = (
            "superglue" if generic_custom
            else "native" if native_supported
            else "superglue" if superglue_supported
            else "unsupported"
        )
        if generic_custom:
            superglue_supported = True
        unsupported_reason = ""
        if connection_method == "unsupported":
            if auth_type == "oauth" or native_auth == "oauth2":
                unsupported_reason = (
                    "This provider requires OAuth. The connected Superglue OSS runtime does not currently "
                    "support managed OAuth; use a provider API token/custom REST connection if available."
                )
            elif db_type and str(db_type).lower() not in SUPPORTED_DATABASE_TYPES:
                unsupported_reason = f"Automatic {db_type} schema discovery is not supported by this Superglue runtime yet."
            else:
                unsupported_reason = superglue_catalog.get("unsupported_reason") or "No supported connection method is configured for this provider yet."
        recommendations.append({
            "integration_key": system_id,
            "name": display_name,
            "system_id": system_id,
            "category": category,
            "db_type": db_type,
            "auth_type": superglue_entry.get("auth_type") or auth_type,
            "auth_schema": superglue_entry.get("auth_schema", []),
            "url_hint": superglue_entry.get("url_hint", ""),
            "icon": superglue_entry.get("icon", "🔌"),
            "priority": item.get("priority", "medium") if isinstance(item, dict) else "medium",
            "reason": item.get("reason", "Recommended by CRM analysis") if isinstance(item, dict) else "Recommended by CRM analysis",
            "business_impact": item.get("business_impact", "") if isinstance(item, dict) else "",
            "how_to_connect": item.get("how_to_connect", "") if isinstance(item, dict) else "",
            # This status is calculated by PARWA after analysis. It is never
            # sent to or used by the independent CRM Analyzer.
            "already_connected": is_connected,
            "connection_verified_by_parwa": is_connected,
            "connection_status": connection.status if connection else "not_connected",
            "connection_state": connection_state,
            "connection_method": connection_method,
            "connection_supported": connection_method != "unsupported",
            "unsupported_reason": unsupported_reason,
            "superglue_supported": superglue_supported,
            "custom_provider_required": generic_custom,
            "superglue_available": bool(superglue_catalog.get("available")),
            "superglue_operations": superglue_catalog.get("operations", []),
            "superglue_documentation": superglue_catalog.get("documentation", ""),
        })
    recommended_agents = [
        item if isinstance(item, dict) else {"name": str(item)}
        for item in (result.get("agents") or [])
        if isinstance(item, (dict, str)) and str(item).strip()
    ]

    from app.api.onboarding_build import STARTER_AGENT_PACK
    if not recommended_agents:
        recommended_agents = [
            {"name": name, "capabilities": capabilities, "priority": "medium"}
            for name, capabilities in STARTER_AGENT_PACK.items()
        ]

    if result.get("error"):
        analysis_summary = (
            "CRM Analyser unavailable — showing starter support-agent suggestions. "
            "Configure the secure analyser to receive personalized integration recommendations."
        )
    elif not result.get("tickets_scanned"):
        analysis_summary = (
            "No ticket history was available to analyze. Connect your CRM or import customer-support tickets, then run the analysis again for personalized recommendations."
        )
    else:
        analysis_summary = (
            result.get("analysis_summary")
            or full_result.get("analysis_summary")
            or f"Analyzed {result.get('tickets_scanned', 0)} tickets. "
               f"Found {len(recommendations)} integration recommendations and {len(recommended_agents)} agent capabilities."
        )

    # Return PARWA's own verified connections separately from Analyzer output.
    connected_list = [
        {"type": row.integration_type, "name": row.name, "status": row.status}
        for row in integration_rows
        if is_integration_verified(row)
    ]

    data_profile = {
        "total_tickets": result.get("tickets_scanned", 0),
        "recommended_agents": recommended_agents,
        "crm_analyser_completed": True,
    }

    # Persist the future field-level requirements separately from provider recommendations.
    integration_requirements = normalize_requirements(result.get("full_result") or result)

    # ── Save to CRMAnalysisResult table (persists across logins) ──
    # Stores the full analysis so the user can see their recommendations
    # on the dashboard later, not just during onboarding.
    analysis_id = None
    try:
        from database.models.crm_analysis import CRMAnalysisResult
        analysis_record = CRMAnalysisResult(
            company_id=str(user.company_id),
            data_profile=data_profile,
            connected_integrations=connected_list,
            detected_gaps=[],
            recommendations=recommendations,
            integration_requirements=integration_requirements,
            analysis_summary=analysis_summary,
            is_actioned=False,
            recommendations_accepted=[],
        )
        db.add(analysis_record)
        db.commit()
        db.refresh(analysis_record)
        analysis_id = str(analysis_record.id)
    except Exception as exc:
        # Don't fail the whole request if DB save fails — the analysis
        # result is still returned to the frontend.
        import logging
        logging.getLogger("parwa.integrations").warning(
            "Failed to save CRMAnalysisResult: %s", str(exc)[:200]
        )

    # Convert to response format
    return AnalyzeIntegrationsResponse(
        company_id=str(user.company_id),
        analyzed_at=datetime.now(timezone.utc).isoformat(),
        connected_integrations=connected_list,
        data_profile=data_profile,
        detected_gaps=[],
        recommendations=recommendations,
        recommended_agents=recommended_agents,
        analysis_id=analysis_id,
        analysis_summary=analysis_summary,
        integration_requirements=integration_requirements,
    )


@router.get(
    "/analyze/stored",
)
async def api_get_stored_analysis(
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Retrieve most recent stored CRM analysis for dashboard display.

    Returns the analysis that was saved during onboarding so users can
    see their recommendations in the dashboard without re-running analysis.

    BC-001: Scoped to authenticated user's company_id.
    """
    from app.services.crm_analyzer_service import CRMAnalyzerService

    result = CRMAnalyzerService(db).get_stored_analysis(str(user.company_id))
    if not result:
        return {
            "success": False,
            "message": "No stored analysis found. Run analysis first.",
        }

    if (result.get("data_profile") or {}).get("crm_analyser_completed") is not True:
        return {
            "success": False,
            "message": "The stored CRM analysis is incomplete. Run the external CRM Analyser again.",
        }

    # The saved Analyzer result is reusable, but connection state can change
    # after analysis. Refresh that display-only state from PARWA's own records.
    from database.models.integration import Integration

    integration_rows = db.query(Integration).filter(
        Integration.company_id == str(user.company_id),
    ).all()

    def _provider_key(value: Any) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")
        aliases = {"google-analytics": "google_analytics", "google-mail": "gmail"}
        return aliases.get(slug, slug.replace("-", "_"))

    connected_by_key = {
        _provider_key(row.integration_type): row
        for row in integration_rows
        if row.integration_type
    }
    recommendations = []
    for item in result.get("recommendations", []) or []:
        if not isinstance(item, dict):
            continue
        recommendation = dict(item)
        key = _provider_key(
            recommendation.get("integration_key")
            or recommendation.get("system_id")
            or recommendation.get("key")
            or recommendation.get("name")
        )
        connection = connected_by_key.get(key)
        verified = is_integration_verified(connection)
        recommendation["already_connected"] = verified
        recommendation["connection_verified_by_parwa"] = verified
        recommendation["connection_status"] = connection.status if connection else "not_connected"
        recommendation["connection_state"] = integration_connection_state(connection)
        recommendations.append(recommendation)

    return {
        "success": True,
        **result,
        "recommendations": recommendations,
        "connected_integrations": [
            {"type": row.integration_type, "name": row.name, "status": row.status}
            for row in integration_rows
            if is_integration_verified(row)
        ],
    }



# ── Customer-facing information requirements checklist ─────────────────

class IntegrationRequirementAnswerRequest(BaseModel):
    """Customer context; this request cannot mark a source as verified."""

    status: Literal[
        "already_provided_elsewhere",
        "available_not_connected",
        "not_sure",
        "not_available",
        "other",
    ]
    source_system: Optional[str] = Field(default=None, max_length=160)
    notes: Optional[str] = Field(default=None, max_length=1000)
    document_ids: Optional[List[str]] = Field(default=None, description="Completed tenant knowledge documents linked to a knowledge requirement")


@router.get("/requirements", response_model=Dict[str, Any])
def api_get_integration_requirements(
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return latest analysis requirements reconciled with verified tenant sources."""
    from database.models.crm_analysis import CRMAnalysisResult

    analysis = (
        db.query(CRMAnalysisResult)
        .filter(CRMAnalysisResult.company_id == str(user.company_id))
        .order_by(CRMAnalysisResult.analyzed_at.desc(), CRMAnalysisResult.created_at.desc())
        .first()
    )
    if not analysis:
        return {"requirements": [], "analysis_id": None, "analyzed_at": None}
    if (analysis.data_profile or {}).get("crm_analyser_completed") is not True:
        raise HTTPException(
            status_code=409,
            detail="CRM Analyser has not completed this analysis. Run the analysis again before answering requirements.",
        )

    requirements = normalize_requirements(analysis.integration_requirements or [], allow_linked_documents=True)
    integrations = db.query(Integration).filter(
        Integration.company_id == str(user.company_id)
    ).all()
    database_connections = db.query(DBConnection).filter(
        DBConnection.company_id == str(user.company_id)
    ).all()
    from database.models.onboarding import KnowledgeDocument
    documents = db.query(KnowledgeDocument).filter(
        KnowledgeDocument.company_id == str(user.company_id),
        KnowledgeDocument.status == "completed",
        KnowledgeDocument.chunk_count > 0,
    ).order_by(KnowledgeDocument.created_at.desc()).limit(100).all()
    documents_by_id = {str(document.id): document for document in documents}
    linked_ids = list({
        document_id
        for requirement in requirements
        for document_id in requirement.get("linked_document_ids", [])
    })
    if linked_ids:
        linked_documents = db.query(KnowledgeDocument).filter(
            KnowledgeDocument.company_id == str(user.company_id),
            KnowledgeDocument.id.in_(linked_ids),
            KnowledgeDocument.status == "completed",
            KnowledgeDocument.chunk_count > 0,
        ).all()
        documents_by_id.update({str(document.id): document for document in linked_documents})
    documents = list(documents_by_id.values())
    enriched = enrich_requirements(requirements, integrations, database_connections)
    for item in enriched:
        item["linked_documents"] = [
            {"id": document_id, "filename": documents_by_id[document_id].filename}
            for document_id in item.get("linked_document_ids", [])
            if document_id in documents_by_id
        ]
    return {
        "requirements": enriched,
        "available_documents": [
            {
                "id": str(document.id),
                "filename": document.filename,
                "file_type": document.file_type,
                "created_at": document.created_at.isoformat() if document.created_at else None,
            }
            for document in documents
        ],
        "analysis_id": str(analysis.id),
        "analyzed_at": analysis.analyzed_at.isoformat() if analysis.analyzed_at else None,
    }


@router.patch("/requirements/{requirement_id}", response_model=Dict[str, Any])
def api_answer_integration_requirement(
    requirement_id: str,
    body: IntegrationRequirementAnswerRequest,
    user: User = Depends(require_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Save a customer answer without changing PARWA's connection evidence."""
    from database.models.crm_analysis import CRMAnalysisResult

    analysis = (
        db.query(CRMAnalysisResult)
        .filter(CRMAnalysisResult.company_id == str(user.company_id))
        .order_by(CRMAnalysisResult.analyzed_at.desc(), CRMAnalysisResult.created_at.desc())
        .first()
    )
    if not analysis:
        raise HTTPException(status_code=404, detail="No saved integration analysis was found.")
    if (analysis.data_profile or {}).get("crm_analyser_completed") is not True:
        raise HTTPException(
            status_code=409,
            detail="CRM Analyser has not completed this analysis. Run the analysis again before answering requirements.",
        )

    requirements = normalize_requirements(analysis.integration_requirements or [], allow_linked_documents=True)
    target = next((item for item in requirements if item["id"] == requirement_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Integration requirement not found.")

    integrations = db.query(Integration).filter(
        Integration.company_id == str(user.company_id)
    ).all()
    database_connections = db.query(DBConnection).filter(
        DBConnection.company_id == str(user.company_id)
    ).all()
    current = enrich_requirements([target], integrations, database_connections)[0]
    if current["status"] == "already_connected":
        raise HTTPException(status_code=409, detail="PARWA has already verified a connected source for this requirement.")

    if body.document_ids is not None:
        document_ids = list(dict.fromkeys(body.document_ids))
        if len(document_ids) > 20:
            raise HTTPException(status_code=422, detail="A requirement can link at most 20 knowledge documents.")
        knowledge_requirement = (
            target.get("requirement_kind") in {"knowledge", "document", "policy"}
            or target.get("source_kind") in {"knowledge", "document", "policy"}
        )
        if document_ids and not knowledge_requirement:
            raise HTTPException(status_code=422, detail="Knowledge documents can only be linked to knowledge or policy requirements.")
        if document_ids:
            from database.models.onboarding import KnowledgeDocument
            owned_documents = db.query(KnowledgeDocument).filter(
                KnowledgeDocument.company_id == str(user.company_id),
                KnowledgeDocument.id.in_(document_ids),
                KnowledgeDocument.status == "completed",
                KnowledgeDocument.chunk_count > 0,
            ).all()
            if len({str(document.id) for document in owned_documents}) != len(document_ids):
                raise HTTPException(status_code=422, detail="One or more selected documents are unavailable or not ready.")
        target["linked_document_ids"] = document_ids

    target["customer_response"] = {
        "status": body.status,
        "source_system": (body.source_system or "").strip()[:160],
        "notes": (body.notes or "").strip()[:1000],
    }
    analysis.integration_requirements = requirements
    analysis.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(analysis)
    updated = enrich_requirements([target], integrations, database_connections)[0]
    from database.models.onboarding import KnowledgeDocument
    linked_ids = updated.get("linked_document_ids") or []
    linked_documents = db.query(KnowledgeDocument).filter(
        KnowledgeDocument.company_id == str(user.company_id),
        KnowledgeDocument.id.in_(linked_ids),
        KnowledgeDocument.status == "completed",
    ).all() if linked_ids else []
    updated["linked_documents"] = [
        {"id": str(document.id), "filename": document.filename}
        for document in linked_documents
    ]
    return {"requirement": updated, "saved": True}
