"""Remove public API execution from app-owned PostgreSQL functions.

Revision ID: 053_revoke_public_app_function_execution
Revises: 052_escalation_vault_payload_columns
"""
from alembic import op

revision = "053_revoke_public_app_function_execution"
down_revision = "052_escalation_vault_payload_columns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # Only functions owned by the migration role are application-owned here.
    # Supabase-managed extension functions (for example pgvector functions
    # owned by supabase_admin) are deliberately left unchanged.
    function_signatures = [
        row[0]
        for row in bind.exec_driver_sql(
            """
            SELECT format(
                '%I.%I(%s)',
                n.nspname,
                p.proname,
                pg_get_function_identity_arguments(p.oid)
            ) AS signature
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'public'
              AND p.prokind = 'f'
              AND p.proowner = (
                  SELECT oid FROM pg_roles WHERE rolname = current_user
              )
            ORDER BY p.proname, pg_get_function_identity_arguments(p.oid)
            """
        ).fetchall()
    ]

    api_roles = [
        row[0]
        for row in bind.exec_driver_sql(
            "SELECT rolname FROM pg_roles "
            "WHERE rolname IN ('anon', 'authenticated') ORDER BY rolname"
        ).fetchall()
    ]
    grantees = ["PUBLIC"] + api_roles
    quoted_grantees = ", ".join(
        "PUBLIC" if role == "PUBLIC" else bind.dialect.identifier_preparer.quote(role)
        for role in grantees
    )

    for signature in function_signatures:
        bind.exec_driver_sql(
            f"REVOKE EXECUTE ON FUNCTION {signature} FROM {quoted_grantees}"
        )


def downgrade() -> None:
    # Do not re-grant public execution to application-owned functions.
    pass
