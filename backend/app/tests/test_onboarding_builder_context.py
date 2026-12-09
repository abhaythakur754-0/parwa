"""Regression tests for loading onboarding knowledge and integration context."""

import asyncio
from unittest.mock import patch

from app.api.onboarding_builder_from_kb import _gather_integrations, _gather_kb_context
from database.models.integration import Integration
from database.models.onboarding import DocumentChunk, KnowledgeDocument


def test_builder_receives_completed_tenant_policy_documents(in_memory_db):
    db = in_memory_db()
    engine = db.get_bind()
    Integration.__table__.create(bind=engine, checkfirst=True)

    policy = KnowledgeDocument(
        company_id="company-a", filename="refund-policy.pdf", file_type="pdf",
        category="policy", status="completed", chunk_count=1,
    )
    pending = KnowledgeDocument(
        company_id="company-a", filename="draft-sop.pdf", file_type="pdf",
        category="sop", status="processing", chunk_count=1,
    )
    other_tenant = KnowledgeDocument(
        company_id="company-b", filename="other-company-policy.pdf", file_type="pdf",
        category="policy", status="completed", chunk_count=1,
    )
    db.add_all([policy, pending, other_tenant])
    db.flush()
    db.add_all([
        DocumentChunk(company_id="company-a", document_id=policy.id, chunk_index=0, content="Refunds are allowed within 30 days."),
        DocumentChunk(company_id="company-a", document_id=pending.id, chunk_index=0, content="Draft rule must not be used."),
        DocumentChunk(company_id="company-b", document_id=other_tenant.id, chunk_index=0, content="Other tenant's private policy."),
    ])
    db.commit()

    with patch("database.base.SessionLocal", return_value=db):
        context = asyncio.run(_gather_kb_context("company-a"))

    assert "[POLICY: refund-policy.pdf]" in context
    assert "Refunds are allowed within 30 days." in context
    assert "Draft rule must not be used." not in context
    assert "Other tenant's private policy." not in context


def test_builder_receives_only_verified_tenant_integrations(in_memory_db):
    db = in_memory_db()
    engine = db.get_bind()
    Integration.__table__.create(bind=engine, checkfirst=True)
    db.add_all([
        Integration(company_id="company-a", integration_type="shopify", name="Shopify", status="active"),
        Integration(company_id="company-a", integration_type="stripe", name="Stripe", status="pending"),
        Integration(company_id="company-b", integration_type="zendesk", name="Zendesk", status="active"),
    ])
    db.commit()

    with patch("database.base.SessionLocal", return_value=db):
        connected = asyncio.run(_gather_integrations("company-a"))

    assert connected == [{"type": "shopify", "status": "active"}]
