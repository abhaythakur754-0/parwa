"""Private, owner-only SHOBH Control Room API foundation.

Access requires both the existing platform-admin authorization and an
explicit server-side user-ID allowlist. An empty allowlist denies everyone.
"""

import os
from typing import FrozenSet

from fastapi import APIRouter, Depends, Response

from app.api.deps import require_platform_admin
from app.exceptions import AuthorizationError
from database.models.core import User

OWNER_ALLOWLIST_ENV = "SHOBH_CONTROL_ROOM_OWNER_USER_IDS"


def _parse_owner_user_ids(raw_value: str | None) -> FrozenSet[str]:
    """Parse comma-separated owner IDs, ignoring empty entries."""
    return frozenset(
        value.strip()
        for value in (raw_value or "").split(",")
        if value.strip()
    )


def _is_allowlisted_platform_owner(
    user_id: str,
    is_platform_admin: bool,
    owner_user_ids: FrozenSet[str],
) -> bool:
    """Return true only for a platform admin explicitly on the owner list."""
    return bool(is_platform_admin and user_id and user_id in owner_user_ids)


def require_control_room_owner(
    user: User = Depends(require_platform_admin),
) -> User:
    """Require platform-admin status plus an explicit owner allowlist entry."""
    owner_user_ids = _parse_owner_user_ids(
        os.getenv(OWNER_ALLOWLIST_ENV, "")
    )
    if not _is_allowlisted_platform_owner(
        str(getattr(user, "id", "")),
        bool(getattr(user, "is_platform_admin", False)),
        owner_user_ids,
    ):
        # Do not reveal whether the allowlist is empty or which IDs it contains.
        raise AuthorizationError(
            message="Insufficient permissions",
            details=None,
        )
    return user


router = APIRouter(
    prefix="/api/admin/control-room",
    tags=["control-room"],
)


@router.get(
    "/overview",
    summary="Owner-only Control Room foundation status",
)
def get_control_room_overview(
    response: Response,
    user: User = Depends(require_control_room_owner),
) -> dict:
    """Return truthful foundation status without inventing telemetry."""
    response.headers["Cache-Control"] = "no-store"
    return {
        "control_room": "SHOBH",
        "access_scope": "platform_owner",
        "mode": "read_only",
        "phase": "foundation",
        "implementation_status": "incomplete",
        "telemetry": {
            "durable_operation_runs": "not_implemented",
            "operation_event_ledger": "not_implemented",
            "incident_ledger": "not_implemented",
            "owner_action_audit": "not_implemented",
        },
        "mutations_enabled": False,
    }
