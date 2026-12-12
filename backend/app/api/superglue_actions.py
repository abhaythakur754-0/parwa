"""PARWA Superglue Actions Router — manage tool action safety classifications.

Separate from the MCP server endpoints (those are for external AI tool invocation).
These are internal API endpoints for viewing / classifying / overriding action safety.

Endpoints:
- GET    /api/superglue/actions             — List safety classifications (BC-001: scoped to company)
- POST   /api/superglue/actions/classify    — Classify a tool name (ephemeral, no persist)
- POST   /api/superglue/actions/persist     — Classify AND persist to DB
- GET    /api/superglue/actions/{tool_id}   — Get one classification
- PATCH  /api/superglue/actions/{tool_id}/override — Toggle approval_required_override
- GET    /api/superglue/actions/executions — Tenant-scoped durable Agent execution history
- POST   /api/superglue/actions/executions/reconcile — Manually reconcile ambiguous execution

BC-001: All queries scoped to authenticated user's company_id.
BC-008: Every endpoint wrapped in try/except.
"""

from datetime import datetime, timezone
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from database.base import get_db
from database.models.core import User

from app.core.action_safety import classify_action, needs_approval
from app.core.regulatory_guardrails import get_applicable_frameworks
from app.schemas.superglue_actions import (
    ActionSafetyResponse,
    ClassifyActionRequest,
    ClassifyActionResponse,
    OverrideRequest,
    PersistClassificationRequest,
    PersistClassificationResponse,
    ReconcileExecutionRequest,
)
from app.services.superglue_action_service import (
    classify_and_persist,
    get_classification,
    list_classifications,
    toggle_override,
)


router = APIRouter(prefix="/api/superglue/actions", tags=["superglue-actions"])


def _row_to_response(r) -> ActionSafetyResponse:
    return ActionSafetyResponse(
        id=r.get("id", ""), tool_id=r.get("tool_id", ""),
        tool_name=r.get("tool_name", ""), safety_level=r.get("safety_level", "read"),
        needs_approval=r.get("needs_approval", False),
        regulatory_frameworks=r.get("regulatory_frameworks", []),
        is_active=r.get("is_active", True),
    )


@router.get("/", response_model=list[ActionSafetyResponse])
def list_actions(
    safety_level: Optional[str] = Query(None),
    active_only: bool = Query(False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List safety classifications for the authenticated user's company. BC-001."""
    try:
        rows = list_classifications(
            str(getattr(user, 'company_id', '')), safety_level, active_only, db_session=db,
        )
        return [_row_to_response(r) for r in rows]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/classify", response_model=ClassifyActionResponse)
def classify_tool(
    body: ClassifyActionRequest,
    user: User = Depends(get_current_user),
):
    """Classify a tool name (ephemeral — does not persist). BC-008."""
    try:
        result = classify_action(body.tool_name, body.tool_description or "")
        return ClassifyActionResponse(
            safety_level=result.level.value,
            needs_approval=needs_approval(result.level),
            matched_keyword=result.matched_keyword,
            reasoning=result.reasoning,
            confidence=result.confidence,
            regulatory_frameworks=get_applicable_frameworks(result.level.value),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/persist", response_model=PersistClassificationResponse)
def persist_classification(
    body: PersistClassificationRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Classify AND persist a tool's safety classification. BC-001."""
    if db is None:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable; safety classification was not persisted",
        )
    try:
        result = classify_and_persist(
            company_id=str(getattr(user, 'company_id', '')),
            tool_id=body.tool_id,
            tool_name=body.tool_name,
            tool_description=body.tool_description or "",
            output_schema=body.output_schema,
            db_session=db,
        )
        return PersistClassificationResponse(**result)
    except Exception:
        raise HTTPException(status_code=500, detail="Unable to persist safety classification")


@router.get("/executions")
def list_tool_executions(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """List the authenticated tenant's durable Agent tool execution ledger.

    Completed executions remain visible after transient recovery queue rows are
    deleted. Raw or encrypted input payloads and provider error bodies are never
    returned by this endpoint. BC-001: every query is scoped to the company.
    """
    if db is None:
        return JSONResponse(
            status_code=503,
            content={"error": {"code": "DATABASE_UNAVAILABLE", "message": "Execution history is unavailable", "details": None}},
        )
    try:
        from database.models.core import TicketToolExecution

        company_id = str(getattr(current_user, "company_id", ""))
        rows = (
            db.query(TicketToolExecution)
            .filter(TicketToolExecution.company_id == company_id)
            .order_by(TicketToolExecution.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "idempotency_key": row.idempotency_key,
                "ticket_id": row.ticket_id,
                "tool_id": row.tool_id,
                "action": row.action,
                "status": row.status,
                "error_summary": (
                    "Provider outcome requires manual reconciliation"
                    if row.status == "ambiguous"
                    else "Operation failed; inspect tenant integration logs"
                    if row.status == "failed"
                    else None
                ),
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "executed_at": row.executed_at.isoformat() if row.executed_at else None,
            }
            for row in rows
        ]
    except Exception:
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "INTERNAL_ERROR", "message": "Unable to load execution history", "details": None}},
        )


@router.post("/executions/reconcile")
def reconcile_tool_execution(
    body: ReconcileExecutionRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Manually reconcile an ambiguous tenant-owned external tool execution.

    Only records in ``ambiguous`` state for the authenticated user's company_id
    can transition to ``completed`` or ``failed`` after operator verification.
    """
    if db is None:
        return JSONResponse(
            status_code=503,
            content={"error": {"code": "DATABASE_UNAVAILABLE", "message": "Execution reconciliation is unavailable", "details": None}},
        )
    try:
        from database.models.core import SuperglueCallQueue, TicketToolExecution

        company_id = str(getattr(current_user, "company_id", ""))
        row = (
            db.query(TicketToolExecution)
            .filter(
                TicketToolExecution.company_id == company_id,
                TicketToolExecution.idempotency_key == body.idempotency_key,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Tool execution not found")
        if row.status != "ambiguous":
            raise HTTPException(
                status_code=409,
                detail=f"Execution status '{row.status}' cannot be manually reconciled",
            )

        now = datetime.now(timezone.utc)
        row.status = body.resolution
        row.executed_at = now if body.resolution == "completed" else None
        row.error_message = (body.note or f"Manually reconciled as {body.resolution}")[:500]

        queue_rows = (
            db.query(SuperglueCallQueue)
            .filter(
                SuperglueCallQueue.company_id == company_id,
                SuperglueCallQueue.idempotency_key == body.idempotency_key,
                SuperglueCallQueue.status == "ambiguous",
            )
            .all()
        )
        for qrow in queue_rows:
            qrow.status = body.resolution
            qrow.completed_at = now
            qrow.error_message = row.error_message

        db.commit()
        return {
            "idempotency_key": row.idempotency_key,
            "ticket_id": row.ticket_id,
            "tool_id": row.tool_id,
            "action": row.action,
            "status": row.status,
            "executed_at": row.executed_at.isoformat() if row.executed_at else None,
        }
    except HTTPException:
        raise
    except Exception:
        if hasattr(db, "rollback"):
            db.rollback()
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "INTERNAL_ERROR", "message": "Unable to reconcile execution", "details": None}},
        )

@router.get("/{tool_id}", response_model=ActionSafetyResponse)
def get_action(
    tool_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Get one persisted safety classification for the authenticated tenant."""
    if db is None:
        raise HTTPException(status_code=404, detail="Action not found")

    result = get_classification(
        str(getattr(user, "company_id", "")),
        tool_id,
        db_session=db,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return _row_to_response(result)


@router.patch("/{tool_id}/override", response_model=ActionSafetyResponse)
def override_action(
    tool_id: str,
    body: OverrideRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Update the approval override for one tenant-owned action."""
    if db is None:
        raise HTTPException(status_code=404, detail="Action not found")

    result = toggle_override(
        str(getattr(user, "company_id", "")),
        tool_id,
        body.approval_required_override,
        db_session=db,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Action not found")
    return _row_to_response(result)

