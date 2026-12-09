"""Regression tests for the forward company_id RLS reconciliation migration."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[2]
    / "database"
    / "alembic"
    / "versions"
    / "055_reconcile_company_id_rls.py"
)
_SPEC = importlib.util.spec_from_file_location("rls_reconciliation", _MIGRATION_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MIGRATION = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MIGRATION)


def _policy(
    *,
    name: str,
    command: str,
    roles: list[str] | None = None,
    qual: str | None = None,
    with_check: str | None = None,
    permissive: str = "PERMISSIVE",
) -> dict[str, object]:
    return {
        "policyname": name,
        "cmd": command,
        "roles": roles or ["public"],
        "qual": qual,
        "with_check": with_check,
        "permissive": permissive,
    }


def test_existing_public_tenant_policies_are_recognized_for_all_commands() -> None:
    predicate = "((company_id)::text = app.current_tenant_id())"
    policies = [
        _policy(name="tenant_select", command="SELECT", qual=predicate),
        _policy(name="tenant_insert", command="INSERT", with_check=predicate),
        _policy(name="tenant_update", command="UPDATE", qual=predicate),
        _policy(name="tenant_delete", command="DELETE", qual=predicate),
    ]

    for command in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        assert _MIGRATION._has_tenant_policy(policies, command)
        assert not _MIGRATION._has_unscoped_public_policy(policies, command)


def test_missing_update_with_check_uses_safe_using_expression() -> None:
    predicate = "company_id = app.current_tenant_id()"
    policy = _policy(name="update", command="UPDATE", qual=predicate)

    assert _MIGRATION._has_tenant_policy([policy], "UPDATE")
    assert not _MIGRATION._has_unscoped_public_policy([policy], "UPDATE")


def test_broad_permissive_policy_is_detected_even_if_tenant_policy_exists() -> None:
    predicate = "company_id = app.current_tenant_id()"
    policies = [
        _policy(name="tenant_select", command="SELECT", qual=predicate),
        _policy(name="legacy_allow_all", command="SELECT", qual="true"),
    ]

    assert _MIGRATION._has_tenant_policy(policies, "SELECT")
    assert _MIGRATION._has_unscoped_public_policy(policies, "SELECT")


def test_restrictive_policy_does_not_count_as_broad_permissive_access() -> None:
    policies = [
        _policy(
            name="restrictive_guard",
            command="SELECT",
            qual="false",
            permissive="RESTRICTIVE",
        )
    ]

    assert not _MIGRATION._has_unscoped_public_policy(policies, "SELECT")


def test_role_specific_broad_policy_is_also_rejected() -> None:
    policies = [
        _policy(
            name="worker_allow_all",
            command="SELECT",
            roles=["variant_agent"],
            qual="true",
        )
    ]

    assert _MIGRATION._has_unscoped_public_policy(policies, "SELECT")


def test_tenant_expression_must_not_contain_an_or_bypass() -> None:
    assert not _MIGRATION._is_tenant_expression(
        "company_id = app.current_tenant_id() OR true"
    )
    assert not _MIGRATION._is_tenant_expression(
        "company_id = app.current_tenant_id() AND status = 'active'"
    )
