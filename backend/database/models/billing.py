"""
Billing Models: subscriptions, invoices, overage_charges, transactions,
webhook_events, cancellation_requests.

Source: CORRECTED_PARWA_Complete_Backend_Documentation.md
BC-001: Every table has company_id.
BC-002: All money fields DECIMAL(10,2) — NEVER float.
"""

from datetime import datetime, timezone

import uuid

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Index, Integer, Numeric, String, Text, ForeignKey, UniqueConstraint
)

from database.base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    tier = Column(String(50), nullable=False, index=True)
    status = Column(String(50), nullable=False, index=True)
    current_period_start = Column(DateTime)
    current_period_end = Column(DateTime)
    cancel_at_period_end = Column(Boolean, default=False)
    paddle_subscription_id = Column(String(255))
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("paddle_invoice_id", name="uq_invoices_provider_invoice_id"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    paddle_invoice_id = Column(String(255))
    amount = Column(Numeric(10, 2), nullable=False)  # BC-002
    currency = Column(String(3), default="USD")
    status = Column(String(50), nullable=False, default="pending")
    invoice_date = Column(DateTime)
    due_date = Column(DateTime)
    paid_at = Column(DateTime)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class OverageCharge(Base):
    __tablename__ = "overage_charges"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    date = Column(Date, nullable=False)
    tickets_over_limit = Column(Integer, nullable=False, default=0)
    charge_amount = Column(Numeric(10, 2), nullable=False, default=0)  # BC-002
    paddle_charge_id = Column(String(255))
    status = Column(String(50), default="pending")  # pending/charged/failed/retry_pending/pending_provider/skipped_below_minimum
    retry_count = Column(Integer, default=0)
    last_retry_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("paddle_transaction_id", name="uq_transactions_provider_transaction_id"),
        Index("ix_transactions_created_at", "created_at"),
    )

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    paddle_transaction_id = Column(String(255))
    amount = Column(Numeric(10, 2), nullable=False)  # BC-002
    currency = Column(String(3), default="USD")
    status = Column(String(50), nullable=False)
    transaction_type = Column(String(50), nullable=False)
    description = Column(Text)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class CancellationRequest(Base):
    __tablename__ = "cancellation_requests"

    id = Column(String(36), primary_key=True, default=_uuid)
    company_id = Column(
        String(36), ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    reason = Column(Text, nullable=False)
    feedback = Column(Text)
    status = Column(String(50), default="pending")
    contacted_at = Column(DateTime)
    resolved_at = Column(DateTime)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
