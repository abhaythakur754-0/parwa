from types import SimpleNamespace

import pytest

from app.api.control_room import (
    OWNER_ALLOWLIST_ENV,
    _control_room_requires_explicit_owner_allowlist,
    _is_allowlisted_platform_owner,
    _parse_owner_user_ids,
    require_control_room_owner,
    router,
)
from app.api.deps import require_platform_admin
from app.exceptions import AuthorizationError


def test_owner_allowlist_parser_trims_and_deduplicates():
    assert _parse_owner_user_ids(" owner-1, ,owner-2,owner-1 ") == {"owner-1", "owner-2"}


def test_development_platform_owner_can_access_without_manual_id_configuration(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv(OWNER_ALLOWLIST_ENV, raising=False)
    user = SimpleNamespace(id="owner-1", is_platform_admin=True, role="owner")
    assert require_control_room_owner(user) is user


def test_production_requires_explicit_owner_allowlist(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv(OWNER_ALLOWLIST_ENV, raising=False)
    user = SimpleNamespace(id="owner-1", is_platform_admin=True, role="owner")
    with pytest.raises(AuthorizationError):
        require_control_room_owner(user)


def test_production_allows_only_exactly_allowlisted_platform_owner(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv(OWNER_ALLOWLIST_ENV, "owner-1")
    allowed = SimpleNamespace(id="owner-1", is_platform_admin=True, role="owner")
    denied = SimpleNamespace(id="owner-2", is_platform_admin=True, role="owner")
    assert require_control_room_owner(allowed) is allowed
    with pytest.raises(AuthorizationError):
        require_control_room_owner(denied)


def test_empty_allowlist_does_not_grant_tenant_owner_access(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv(OWNER_ALLOWLIST_ENV, raising=False)
    tenant_owner = SimpleNamespace(id="tenant-1", is_platform_admin=False, role="owner")
    with pytest.raises(AuthorizationError):
        require_control_room_owner(tenant_owner)


def test_explicit_allowlist_policy_rejects_empty_allowlist():
    assert not _is_allowlisted_platform_owner(
        "owner-1", True, "owner", frozenset(), require_explicit_allowlist=True
    )


def test_optional_allowlist_narrows_access():
    assert _is_allowlisted_platform_owner("owner-1", True, "owner", frozenset({"owner-1"}))
    assert not _is_allowlisted_platform_owner("owner-2", True, "owner", frozenset({"owner-1"}))


def test_non_owner_platform_admin_is_rejected():
    assert not _is_allowlisted_platform_owner("admin-1", True, "admin", frozenset())


def test_non_platform_admin_is_rejected_even_when_allowlisted():
    assert not _is_allowlisted_platform_owner("owner-1", False, "owner", frozenset({"owner-1"}))


def test_environment_detection_uses_validated_settings_when_env_is_unset(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.setattr("app.config.get_settings", lambda: SimpleNamespace(ENVIRONMENT="production"))
    assert _control_room_requires_explicit_owner_allowlist() is True


def test_environment_detection_fails_closed_when_settings_cannot_be_loaded(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    def unavailable():
        raise RuntimeError("settings unavailable")
    monkeypatch.setattr("app.config.get_settings", unavailable)
    assert _control_room_requires_explicit_owner_allowlist() is True


def test_route_has_platform_admin_dependency():
    route = next(r for r in router.routes if getattr(r, "path", None) == "/api/admin/control-room/overview")
    owner_dep = next(d for d in route.dependant.dependencies if d.call is require_control_room_owner)
    assert any(d.call is require_platform_admin for d in owner_dep.dependencies)
