from types import SimpleNamespace

import pytest
from fastapi import Response

from app.api.control_room import (
    OWNER_ALLOWLIST_ENV,
    _is_allowlisted_platform_owner,
    _parse_owner_user_ids,
    get_control_room_overview,
    require_control_room_owner,
    router,
)
from app.api.deps import require_platform_admin
from app.exceptions import AuthorizationError


def test_owner_allowlist_parser_trims_and_deduplicates():
    assert _parse_owner_user_ids(" owner-1, ,owner-2,owner-1 ") == {
        "owner-1",
        "owner-2",
    }


def test_empty_owner_allowlist_fails_closed(monkeypatch):
    monkeypatch.delenv(OWNER_ALLOWLIST_ENV, raising=False)
    user = SimpleNamespace(id="owner-1", is_platform_admin=True)
    with pytest.raises(AuthorizationError):
        require_control_room_owner(user)


def test_only_allowlisted_platform_admin_is_accepted():
    assert _is_allowlisted_platform_owner(
        "owner-1", True, frozenset({"owner-1"})
    )
    assert not _is_allowlisted_platform_owner(
        "admin-2", True, frozenset({"owner-1"})
    )
    assert not _is_allowlisted_platform_owner(
        "owner-1", False, frozenset({"owner-1"})
    )


def test_non_allowlisted_platform_admin_is_denied(monkeypatch):
    monkeypatch.setenv(OWNER_ALLOWLIST_ENV, "owner-1")
    user = SimpleNamespace(id="other-admin", is_platform_admin=True)
    with pytest.raises(AuthorizationError):
        require_control_room_owner(user)


def test_route_has_both_platform_admin_and_owner_guards():
    route = next(
        route for route in router.routes
        if getattr(route, "path", None) == "/api/admin/control-room/overview"
    )
    owner_dependency = next(
        dependency for dependency in route.dependant.dependencies
        if dependency.call is require_control_room_owner
    )
    assert any(
        dependency.call is require_platform_admin
        for dependency in owner_dependency.dependencies
    )


def test_overview_is_truthful_read_only_and_not_cacheable():
    response = Response()
    result = get_control_room_overview(
        response=response,
        user=SimpleNamespace(id="owner-1", is_platform_admin=True),
    )
    assert result["control_room"] == "SHOBH"
    assert result["mode"] == "read_only"
    assert result["implementation_status"] == "incomplete"
    assert result["mutations_enabled"] is False
    assert set(result["telemetry"].values()) == {"not_implemented"}
    assert response.headers["Cache-Control"] == "no-store"
    assert "owner-1" not in str(result)


def test_allowlisted_platform_admin_is_accepted(monkeypatch):
    monkeypatch.setenv(OWNER_ALLOWLIST_ENV, "owner-1,owner-2")
    user = SimpleNamespace(id="owner-1", is_platform_admin=True)
    assert require_control_room_owner(user) is user


def test_non_platform_admin_is_rejected_even_when_allowlisted(monkeypatch):
    monkeypatch.setenv(OWNER_ALLOWLIST_ENV, "owner-1")
    user = SimpleNamespace(id="owner-1", is_platform_admin=False)
    with pytest.raises(AuthorizationError):
        require_control_room_owner(user)
