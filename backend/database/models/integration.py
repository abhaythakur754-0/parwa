"""
Integration Models: integrations, rest_connectors, webhook_integrations,
mcp_connections, db_connections, event_buffer, error_log,
audit_trail, outgoing_webhooks.

Source: CORRECTED_PARWA_Complete_Backend_Documentation.md
BC-001: Every table has company_id.
"""

from datetime import datetime, timezone

import uuid

from sqlalchemy import (
    Boolean, Column, DateTime, Index, Integer, String, Text, ForeignKey, UniqueConstraint
)

from database.base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Integration(Base):
    __tablename__ = "integrations"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    integration_type = Column(String(100), nullable=False)
    name = Column(String(255))
    status = Column(String(50), default="disconnected")
    credentials_encrypted = Column(Text)
    settings = Column(Text, default="{}")
    last_sync = Column(DateTime)
    error_message = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class SuperglueTenantAccount(Base):
    """Per-tenant Superglue service account; its API key is encrypted at rest."""

    __tablename__ = "superglue_tenant_accounts"
    __table_args__ = (
        UniqueConstraint("company_id", name="uq_superglue_tenant_account_company"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    service_account_id = Column(String(255), nullable=False, unique=True)
    api_key_encrypted = Column(Text, nullable=False)
    status = Column(String(30), nullable=False, default="active")
    error_message = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class RESTConnector(Base):
    __tablename__ = "rest_connectors"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    integration_id = Column(
        String(36), ForeignKey("integrations.id", ondelete="CASCADE"),
        nullable=False,
    )
    base_url = Column(String(500), nullable=False)
    # bearer, basic, api_key, oauth2
    auth_type = Column(String(50), nullable=False)
    auth_config_encrypted = Column(Text)  # Fernet-encrypted auth credentials
    headers = Column(Text, default="{}")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class WebhookIntegration(Base):
    __tablename__ = "webhook_integrations"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    integration_id = Column(
        String(36), ForeignKey("integrations.id", ondelete="CASCADE"),
        nullable=False,
    )
    webhook_url = Column(String(500), nullable=False)
    secret = Column(String(255))
    events = Column(Text, default="[]")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class MCPConnection(Base):
    __tablename__ = "mcp_connections"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name = Column(String(255), nullable=False)
    server_url = Column(String(500))
    auth_token_encrypted = Column(Text)  # Fernet-encrypted MCP auth token
    status = Column(String(50), default="disconnected")
    capabilities = Column(Text, default="[]")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class DBConnection(Base):
    __tablename__ = "db_connections"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name = Column(String(255), nullable=False)
    # postgresql, mysql, mongodb
    db_type = Column(String(50), nullable=False)
    connection_string_encrypted = Column(Text)  # Fernet-encrypted DB connection string
    is_readonly = Column(Boolean, default=True)
    status = Column(String(50), default="disconnected")
    # Schema analysis from Superglue auto.read — used by 8-node pipeline
    # for ticket solving context. JSON: {"tables": [...], "summary": str, "analyzed_at": str}
    schema_analysis = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class EventBuffer(Base):
    __tablename__ = "event_buffer"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    session_id = Column(String(36), ForeignKey("tickets.id", ondelete="CASCADE"))
    event_type = Column(String(100), nullable=False)
    event_data = Column(Text)
    # 24h default (BC-005)
    ttl_seconds = Column(Integer, default=86400)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class ErrorLog(Base):
    __tablename__ = "error_log"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    error_type = Column(String(100), nullable=False)
    error_message = Column(Text, nullable=False)
    stack_trace = Column(Text)
    path = Column(String(500))
    method = Column(String(10))
    status_code = Column(Integer)
    correlation_id = Column(String(36))
    resolved = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class AuditTrail(Base):
    __tablename__ = "audit_trail"
    __table_args__ = (Index("ix_audit_trail_created_at", "created_at"),)

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    actor_id = Column(String(36))
    # user, system, api_key
    actor_type = Column(String(50), nullable=False)
    action = Column(String(100), nullable=False)
    resource_type = Column(String(100))
    resource_id = Column(String(36))
    old_value = Column(Text)
    new_value = Column(Text)
    ip_address = Column(String(45))
    user_agent = Column(String(500))
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class OutgoingWebhook(Base):
    __tablename__ = "outgoing_webhooks"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    name = Column(String(255), nullable=False)
    url = Column(String(500), nullable=False)
    secret = Column(String(255))
    events = Column(Text, default="[]")
    is_active = Column(Boolean, default=True)
    last_delivery_at = Column(DateTime)
    last_status = Column(String(50))
    failure_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
