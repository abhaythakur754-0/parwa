"""Pin a safe search_path on application-owned PL/pgSQL functions.

Revision ID: 056_harden_public_function_search_path
Revises: 055_reconcile_company_id_rls

The Supabase database advisor reported application functions that inherited a
mutable caller search_path. Restrict the change to public PL/pgSQL functions
owned by the migration role, and leave extension functions and SECURITY
DEFINER functions untouched.
"""
from __future__ import annotations

from alembic import op

revision = "056_harden_public_function_search_path"
down_revision = "055_reconcile_company_id_rls"
branch_labels = None
depends_on = None


_FUNCTION_SEARCH_PATH = "pg_catalog, public, pg_temp"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # Use the migration role as the ownership boundary. Supabase extension
    # functions are managed by other roles, and SECURITY DEFINER functions
    # require their own explicit review rather than a blanket change.
    signatures = [
        row[0]
        for row in bind.exec_driver_sql(
            """
            SELECT quote_ident(n.nspname) || '.' || quote_ident(p.proname)
                   || '(' || pg_get_function_identity_arguments(p.oid) || ')' AS signature
            FROM pg_proc AS p
            JOIN pg_namespace AS n ON n.oid = p.pronamespace
            JOIN pg_language AS l ON l.oid = p.prolang
            WHERE n.nspname = 'public'
              AND p.prokind = 'f'
              AND l.lanname = 'plpgsql'
              AND NOT p.prosecdef
              AND p.proowner = (
                  SELECT oid FROM pg_roles WHERE rolname = current_user
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM unnest(COALESCE(p.proconfig, ARRAY[]::text[])) AS setting(value)
                  WHERE lower(split_part(setting.value, '=', 1)) = 'search_path'
              )
            ORDER BY p.proname, pg_get_function_identity_arguments(p.oid)
            """
        ).fetchall()
    ]

    for signature in signatures:
        bind.exec_driver_sql(
            f"ALTER FUNCTION {signature} SET search_path TO {_FUNCTION_SEARCH_PATH}"
        )


def downgrade() -> None:
    # Forward-only hardening: dropping a pinned path would restore mutable
    # caller-controlled resolution. Keep the security property on downgrade.
    pass
