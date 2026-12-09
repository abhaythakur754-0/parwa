"""Tenant-scoped policy labels passed into the live support-ticket context."""

from unittest.mock import patch

from app.core.parwa_pipeline.nodes.node_3_knowledge_fetch import _annotate_tenant_kb_results
from database.models.onboarding import KnowledgeDocument


def test_retrieved_policy_documents_are_labelled_for_the_reasoning_node(in_memory_db):
    db = in_memory_db()
    policy = KnowledgeDocument(
        company_id="company-a",
        filename="refund-rulebook.pdf",
        file_type="pdf",
        category="policy",
        status="completed",
        chunk_count=1,
    )
    procedure = KnowledgeDocument(
        company_id="company-a",
        filename="refund-workflow.pdf",
        file_type="pdf",
        category="sop",
        status="completed",
        chunk_count=1,
    )
    db.add_all([policy, procedure])
    db.flush()

    foreign_policy = KnowledgeDocument(
        company_id="company-b",
        filename="private-policy.pdf",
        file_type="pdf",
        category="policy",
        status="completed",
        chunk_count=1,
    )
    db.add(foreign_policy)
    db.commit()

    results = [
        {"source": f"tenant_kb:{policy.id}", "content": "Refunds are allowed within 30 days.", "section": "C"},
        {"source": f"tenant_kb:{procedure.id}", "content": "Escalate refunds above the approval threshold.", "section": "C"},
        {"source": f"tenant_kb:{foreign_policy.id}", "content": "Private company policy.", "section": "C"},
    ]

    with patch("database.base.SessionLocal", return_value=db):
        enriched = _annotate_tenant_kb_results(results, "company-a")

    assert enriched[0]["document_category"] == "policy"
    assert enriched[0]["document_name"] == "refund-rulebook.pdf"
    assert "[COMPANY POLICY: refund-rulebook.pdf]" in enriched[0]["content"]
    assert enriched[1]["document_category"] == "sop"
    assert "[COMPANY SOP: refund-workflow.pdf]" in enriched[1]["content"]
    assert "document_category" not in enriched[2]
    assert enriched[2]["content"] == "Private company policy."
