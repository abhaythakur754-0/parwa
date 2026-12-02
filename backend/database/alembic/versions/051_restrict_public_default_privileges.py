"""Restrict API-role defaults for future Postgres-owned public objects.

Revision ID: 051_restrict_public_default_privileges
Revises: 050_jarvis_rls_and_vault_retry
"""
from alembic import op

revision = "051_restrict_public_default_privileges"
down_revision = "050_jarvis_rls_and_vault_retry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    # Keep service_role grants intact: server-side application helpers use the
    # service key. Remove automatic public/API-role access only.
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
        REVOKE ALL ON TABLES FROM anon, authenticated
        """
    )
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
        REVOKE ALL ON SEQUENCES FROM anon, authenticated
        """
    )
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
        REVOKE ALL ON FUNCTIONS FROM anon, authenticated
        """
    )

    # PostgreSQL grants EXECUTE to PUBLIC on newly created functions globally
    # by default. This revoke must be global (not IN SCHEMA); grant EXECUTE
    # explicitly to any API role that needs to call a new function.
    op.execute(
        """
        ALTER DEFAULT PRIVILEGES FOR ROLE postgres
        REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC
        """
    )


def downgrade() -> None:
    # Deliberately do not restore broad default API grants on downgrade.
    pass
