"""Space-worker database-role guard regression tests."""

from run_space_worker import _restricted_role_violations


def test_variant_agent_nobypassrls_is_accepted() -> None:
    assert _restricted_role_violations("variant_agent", False, False) == []


def test_superuser_role_is_rejected() -> None:
    violations = _restricted_role_violations("variant_agent", True, False)
    assert any("SUPERUSER" in message for message in violations)


def test_non_superuser_bypassrls_role_is_rejected() -> None:
    violations = _restricted_role_violations("postgres", False, True)
    assert any("BYPASSRLS" in message for message in violations)


def test_unexpected_database_login_is_rejected() -> None:
    violations = _restricted_role_violations("postgres", False, False)
    assert any("expected database role" in message for message in violations)


def test_inherited_privileged_role_is_rejected() -> None:
    violations = _restricted_role_violations(
        "variant_agent", False, False, has_elevated_membership=True
    )
    assert any("inherit a SUPERUSER or BYPASSRLS role" in message for message in violations)
