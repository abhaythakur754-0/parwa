"""Reconcile Row-Level Security for every public table carrying company_id.

Revision ID: 055_reconcile_company_id_rls
Revises: 054_jarvis_restricted_storage

The original 022 migration protected only the table list known at that time.
Later tables acquired company_id columns, but not every forward migration added
matching tenant policies.  This migration repairs the live schema from its
actual catalog rather than relying on a stale hard-coded table list.

Policies are permissive only for rows whose company_id matches the transaction-
local tenant context. Existing broader policies available to non-bypass roles
are rejected instead of being silently combined with the tenant predicate
(permissive policies are ORed together by PostgreSQL).
"""
from __future__ import annotations

import re
from typing import Any

from alembic import op
import sqlalchemy as sa

revision = "055_reconcile_company_id_rls"
down_revision = "054_jarvis_restricted_storage"
branch_labels = None
depends_on = None

_POLICY_PREFIX = "parwa_company_id_tenant"


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def _is_tenant_expression(expression: Any) -> bool:
    """Accept only the exact tenant equality; substring checks can miss OR bypasses."""
    if not expression:
        return False

    normalized = str(expression).strip().lower().replace('"', "")
    # pg_policies adds redundant outer parentheses. Remove only balanced
    # parentheses that wrap the complete expression, not function-call or
    # column-cast parentheses inside it.
    while normalized.startswith("(") and normalized.endswith(")"):
        depth = 0
        wraps_expression = True
        for index, char in enumerate(normalized):
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0 and index != len(normalized) - 1:
                    wraps_expression = False
                    break
        if not wraps_expression or depth != 0:
            break
        normalized = normalized[1:-1].strip()

    normalized = re.sub(r"\s+", "", normalized)
    return re.fullmatch(
        r"\(?company_id\)?(?:::text)?=app\.current_tenant_id\(\)",
        normalized,
    ) is not None


def _policy_applies_to_command(policy: Any, command: str) -> bool:
    return str(policy["cmd"]).upper() in {"ALL", command}


def _has_tenant_policy(policies: list[Any], command: str) -> bool:
    for policy in policies:
        role_names = {str(role).lower() for role in (policy["roles"] or [])}
        if "public" not in role_names:
            continue
        if not _policy_applies_to_command(policy, command):
            continue
        if str(policy["permissive"]).upper() != "PERMISSIVE":
            continue

        using_expression = policy["qual"]
        check_expression = policy["with_check"] or using_expression
        if command == "INSERT":
            if _is_tenant_expression(check_expression):
                return True
        elif command == "UPDATE":
            if (_is_tenant_expression(using_expression)
                    and _is_tenant_expression(check_expression)):
                return True
        elif _is_tenant_expression(using_expression):
            return True
    return False


def _has_unscoped_public_policy(policies: list[Any], command: str) -> bool:
    """A broad permissive policy for any non-bypass role would defeat RLS."""
    for policy in policies:
        if not _policy_applies_to_command(policy, command):
            continue
        if str(policy["permissive"]).upper() != "PERMISSIVE":
            continue

        using_expression = policy["qual"]
        check_expression = policy["with_check"] or using_expression
        expression = check_expression if command == "INSERT" else using_expression
        if not _is_tenant_expression(expression):
            return True
        if command == "UPDATE" and not _is_tenant_expression(check_expression):
            return True
    return False


def _create_tenant_policy(bind: Any, table_name: str, command: str) -> None:
    preparer = bind.dialect.identifier_preparer
    table = preparer.quote(table_name)
    policy = preparer.quote(f"{_POLICY_PREFIX}_{command.lower()}")
    qualified_table = f"public.{table}"
    tenant_predicate = "(company_id)::text = app.current_tenant_id()"

    if command == "SELECT":
        sql = (
            f"CREATE POLICY {policy} ON {qualified_table} "
            f"FOR SELECT TO PUBLIC USING ({tenant_predicate})"
        )
    elif command == "INSERT":
        sql = (
            f"CREATE POLICY {policy} ON {qualified_table} "
            f"FOR INSERT TO PUBLIC WITH CHECK ({tenant_predicate})"
        )
    elif command == "UPDATE":
        sql = (
            f"CREATE POLICY {policy} ON {qualified_table} "
            f"FOR UPDATE TO PUBLIC USING ({tenant_predicate}) "
            f"WITH CHECK ({tenant_predicate})"
        )
    elif command == "DELETE":
        sql = (
            f"CREATE POLICY {policy} ON {qualified_table} "
            f"FOR DELETE TO PUBLIC USING ({tenant_predicate})"
        )
    else:  # pragma: no cover - internal constant guard
        raise ValueError(f"Unsupported RLS command: {command}")

    bind.exec_driver_sql(sql)


def upgrade() -> None:
    if not _is_postgres():
        return

    bind = op.get_bind()
    bind.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS app")
    bind.exec_driver_sql(
        """
        CREATE OR REPLACE FUNCTION app.current_tenant_id()
        RETURNS TEXT
        LANGUAGE SQL
        STABLE
        SECURITY INVOKER
        SET search_path = pg_catalog
        AS $$
          SELECT NULLIF(pg_catalog.current_setting('app.current_tenant_id', true), '')::TEXT;
        $$
        """
    )
    # RLS policies invoke this schema-qualified helper for any restricted DB
    # role. The schema contains only this non-definer context function.
    bind.exec_driver_sql("REVOKE CREATE ON SCHEMA app FROM PUBLIC")
    bind.exec_driver_sql("GRANT USAGE ON SCHEMA app TO PUBLIC")

    table_names = bind.execute(
        sa.text(
            """
            SELECT DISTINCT c.relname, c.relrowsecurity
            FROM pg_class AS c
            JOIN pg_namespace AS n ON n.oid = c.relnamespace
            JOIN pg_attribute AS a ON a.attrelid = c.oid
            WHERE n.nspname = 'public'
              AND c.relkind IN ('r', 'p')
              AND a.attname = 'company_id'
              AND a.attnum > 0
              AND NOT a.attisdropped
            ORDER BY c.relname
            """
        )
    ).all()

    # Load the current policies once. A permissive policy combines
    # with another permissive policy using OR, so broader policies must never
    # be silently left alongside the tenant boundary.
    policies_by_table: dict[str, list[Any]] = {}
    for policy in bind.execute(
        sa.text(
            """
            SELECT p.tablename, p.permissive, p.roles, p.cmd, p.qual, p.with_check
            FROM pg_policies AS p
            WHERE p.schemaname = 'public'
              AND (
                'public' = ANY(p.roles)
                OR EXISTS (
                  SELECT 1
                  FROM unnest(p.roles) AS policy_role(role_name)
                  JOIN pg_roles AS r ON r.rolname = policy_role.role_name
                  WHERE NOT r.rolsuper AND NOT r.rolbypassrls
                )
              )
            """
        )
    ).mappings():
        policies_by_table.setdefault(str(policy["tablename"]), []).append(policy)

    policy_commands = ("SELECT", "INSERT", "UPDATE", "DELETE")
    for table_name, rls_enabled in table_names:
        table_name = str(table_name)
        if not bool(rls_enabled):
            table = bind.dialect.identifier_preparer.quote(table_name)
            bind.exec_driver_sql(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        table_policies = policies_by_table.get(table_name, [])

        for command in policy_commands:
            # PostgreSQL ORs permissive policies. Detect broad access first,
            # even when a tenant-scoped policy also exists for this command.
            if _has_unscoped_public_policy(table_policies, command):
                raise RuntimeError(
                    "Refusing to retain a broader permissive policy for a "
                    f"non-bypass role: public.{table_name} ({command})"
                )
            if _has_tenant_policy(table_policies, command):
                continue
            _create_tenant_policy(bind, table_name, command)


def downgrade() -> None:
    # Forward-only security repair: removing the policies would recreate the
    # tenant-isolation gap. Keep the RLS controls in place on rollback.
    pass
