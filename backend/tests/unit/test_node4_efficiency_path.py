"""Regression tests for the conservative low-risk Node 4 efficiency path."""

from unittest.mock import AsyncMock

import pytest

from app.core.parwa_pipeline.nodes import node_4_reasoning_engine as node4


TICKETS = [
    ("Where can I download my invoice?", "faq", "simple"),
    ("What are your support hours on weekends?", "faq", "simple"),
    ("How do I update my notification preferences?", "general", "simple"),
    ("Does the product support CSV exports?", "product_information", "simple"),
    ("Can you explain how team invitations work?", "faq", "medium"),
    ("How do I change the language in my account?", "general", "simple"),
    ("What is included in the professional plan?", "product_information", "medium"),
    ("Where can I find the account activity page?", "faq", "simple"),
    ("Can I download a copy of my profile information?", "general", "medium"),
    ("How do I configure email notifications?", "faq", "medium"),
    ("Does the dashboard support dark mode?", "product_information", "simple"),
    ("Where can I find the API documentation?", "faq", "simple"),
    ("How do I invite a colleague to my workspace?", "general", "medium"),
    ("What file formats can I upload?", "product_information", "simple"),
    ("How can I view my previous support conversations?", "faq", "medium"),
    ("Where are the workspace settings?", "general", "simple"),
    ("Does the service provide an export history?", "product_information", "medium"),
    ("How do I change the display name shown in my profile?", "general", "medium"),
    ("Where can I read the cancellation policy?", "faq", "medium"),
    ("Can you explain the difference between the available plans?", "product_information", "medium"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("query,ticket_type,complexity", TICKETS)
async def test_low_risk_ticket_uses_one_grounded_synthesis_call(
    monkeypatch, query, ticket_type, complexity
):
    """Twenty routine information tickets should bypass repeated Node 4 reasoning."""
    synthesize = AsyncMock(return_value="Here is the information from the knowledge base.")
    monkeypatch.setattr(node4, "run_llm_techniques", AsyncMock(return_value=([], None, 0)))
    monkeypatch.setattr(node4, "_synthesize_final_answer", synthesize)
    monkeypatch.setattr(node4, "_safety_net", lambda answer: (True, "safe"))
    monkeypatch.setattr(node4, "_numerical_consistency_check", lambda answer, kb: (True, []))
    monkeypatch.setattr(node4, "_answer_structure_validator", lambda answer: (True, "ok"))
    monkeypatch.setattr(node4, "_zero_shot_validate", lambda answer, kb: 0.95)

    state = {
        "ticket_id": "synthetic-ticket",
        "tenant_id": "synthetic-tenant",
        "lane": "FULL",
        "query": query,
        "ticket_type": ticket_type,
        "complexity": complexity,
        "required_action": "inform",
        "action_details": {},
        "knowledge_context": [
            {"content": "Support documentation: account settings, product features, and help resources."}
        ],
        "customer_context": {},
        "crm_data": {},
        "total_token_usage": 0,
        "metadata": {},
    }

    result = await node4.node_4_reasoning_engine(state)

    assert result["combined_answer"] == "Here is the information from the knowledge base."
    assert result["node_4_token_usage"] == 1
    assert result["total_token_usage"] == 1
    synthesize.assert_awaited_once()


@pytest.mark.parametrize(
    "overrides",
    [
        {"complexity": "complex"},
        {"ticket_type": "fraud_security"},
        {"ticket_type": "legal_review"},
        {"ticket_type": "refund_request", "required_action": "refund"},
        {"required_action": "process"},
        {"connected_databases": [{"name": "orders", "db_type": "postgres"}]},
        {"external_data_required": True},
        {"force_human_handoff": True},
        {"action_details": {"amount": 25}},
    ],
)
def test_high_risk_or_action_tickets_keep_full_reasoning(overrides):
    state = {
        "complexity": "medium",
        "ticket_type": "general",
        "required_action": "inform",
        "action_details": {},
    }
    state.update(overrides)

    assert node4._can_use_efficient_answer_path(state) is False
