"""Deterministic Node 4 efficiency evaluation using real reasoning/validation code.

The model boundary is stubbed; Node 4 synthesis, baseline reasoning, and CoVe
verification remain real. This is deliberately a node-level evaluation, not a
claim that the complete LangGraph has been exercised.
"""

from unittest.mock import AsyncMock

import pytest

from app.core.parwa_pipeline.nodes import node_4_reasoning_engine as node4
from app.core.parwa_pipeline.nodes import node_4_5_cove as cove


TICKETS = [
    ("Where can I download my invoice?", "faq", "simple",
     "According to the Workspace Help Policy, invoices are available from Billing > Invoices in your workspace. The help center explains how to download the PDF copy."),
    ("What are your support hours on weekends?", "faq", "simple",
     "According to the Support Hours Policy, the support team is available Monday to Friday from 9 AM to 5 PM. Weekend support hours are not listed in the published schedule."),
    ("How do I update notification preferences?", "general", "simple",
     "According to the Workspace Help Policy, notification preferences are managed under Settings > Notifications. You can review the available email and in-app options there."),
    ("Does the product support CSV exports?", "product_information", "simple",
     "According to the Product Features Policy, CSV exports are available from Reports > Export. The export page provides the supported download options."),
    ("How do team invitations work?", "faq", "medium",
     "According to the Workspace Help Policy, team invitations are sent by email from Settings > Team. The invited colleague follows the email link to join the workspace."),
    ("How do I change my account language?", "general", "simple",
     "According to the Account Settings Policy, the display language is managed from Profile > Preferences. The language menu shows the options enabled for your workspace."),
    ("What is included in the professional plan?", "product_information", "medium",
     "According to the Plan Features Policy, the professional plan includes AI support agents, ticket management, a knowledge base, and analytics. Your workspace plan page lists its active entitlements."),
    ("Where can I find account activity?", "faq", "simple",
     "According to the Account Activity Policy, recent account events are available from Settings > Activity. The page displays the activity history visible to your account role."),
    ("Can I download my profile information?", "general", "medium",
     "According to the Data Export Policy, profile information can be requested from Settings > Privacy > Export. The export page explains the available data categories and download format."),
    ("How do I configure email notifications?", "faq", "medium",
     "According to the Notification Settings Policy, email notifications are configured under Settings > Notifications > Email. You can enable or disable the listed notification categories there."),
    ("Does the dashboard support dark mode?", "product_information", "simple",
     "According to the Display Preferences Policy, the dashboard theme is managed under Profile > Appearance. Select the available dark theme option if it is enabled for your workspace."),
    ("Where can I find the API documentation?", "faq", "simple",
     "According to the Developer Resources Policy, API documentation is available in the developer portal. The portal contains endpoint descriptions, authentication guidance, and integration examples."),
    ("How do I invite a colleague to my workspace?", "general", "medium",
     "According to the Workspace Help Policy, workspace invitations are managed from Settings > Team. Enter your colleague's work email and send the invitation from that page."),
    ("What file formats can I upload?", "product_information", "simple",
     "According to the File Upload Policy, supported uploads include PDF, DOCX, CSV, and TXT documents. The upload screen displays the accepted formats for each knowledge source."),
    ("How can I view previous support conversations?", "faq", "medium",
     "According to the Support History Policy, previous conversations are available from the Support > History page. Open a conversation to review its messages and resolution status."),
    ("Where are workspace settings?", "general", "simple",
     "According to the Workspace Settings Policy, workspace controls are available from the Settings menu. Access to individual sections depends on your assigned workspace role."),
    ("Does the service provide export history?", "product_information", "medium",
     "According to the Data Export Policy, completed exports are listed under Settings > Privacy > Export History. The page shows the export records available to your account."),
    ("How do I change the display name on my profile?", "general", "medium",
     "According to the Profile Settings Policy, your display name is managed under Profile > Personal Details. Save the updated name from that page to apply the change."),
    ("Where can I read the cancellation policy?", "faq", "medium",
     "According to the Subscription Cancellation Policy, cancellation terms are available from Billing > Subscription > Terms. Review the policy before submitting a cancellation request."),
    ("Can you explain the difference between the available plans?", "product_information", "medium",
     "According to the Plan Comparison Policy, available plans differ by agent capacity, ticket allowance, and included support features. The plan comparison page lists the current entitlements."),
]


def _state(query, ticket_type, complexity, knowledge):
    return {
        "ticket_id": "synthetic-efficiency-ticket",
        "tenant_id": "synthetic-efficiency-tenant",
        "lane": "FULL",
        "query": query,
        "ticket_type": ticket_type,
        "complexity": complexity,
        "required_action": "inform",
        "action_details": {},
        "knowledge_context": [{"content": knowledge}],
        "customer_context": {},
        "crm_data": {},
        "total_token_usage": 0,
        "metadata": {},
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("query,ticket_type,complexity,answer", TICKETS)
async def test_twenty_synthetic_tickets_compare_real_node4_paths(
    monkeypatch, query, ticket_type, complexity, answer
):
    """Compare actual Node 4 baseline and shortcut using a deterministic model stub."""
    knowledge = answer
    state = _state(query, ticket_type, complexity, knowledge)

    async def model_reply(prompt, **kwargs):
        if "Break this customer question into exactly 3 sub-problems" in prompt:
            return (
                "1. Identify the requested workspace information.\n"
                "2. Find the matching policy details.\n"
                "3. Explain the relevant customer steps."
            )
        if "Review this customer support answer for factual correctness" in prompt:
            return "VALID: YES\nCONFIDENCE: 0.95"
        return answer

    # Optimized execution: actual Node 4 synthesis and validators; only provider I/O is stubbed.
    monkeypatch.setattr(node4, "llm_call", AsyncMock(side_effect=model_reply))
    optimized = await node4.node_4_reasoning_engine(dict(state))
    optimized_calls = node4.llm_call.await_count

    assert optimized["combined_answer"] == answer
    assert optimized["node_4_token_usage"] == 1
    assert optimized_calls == 1

    # CoVe is also real and must verify the produced claims without regeneration.
    cove_result = await cove.node_4_5_chain_of_verification({
        **state,
        "combined_answer": optimized["combined_answer"],
    })
    assert cove_result["verification_score"] >= cove.VERIFICATION_THRESHOLD
    assert cove_result.get("cove_regenerated", False) is False

    # Baseline execution: force the existing multi-step Node 4 reasoning path.
    baseline_state = dict(state)
    monkeypatch.setattr(node4, "_can_use_efficient_answer_path", lambda _state: False)
    monkeypatch.setattr(
        node4, "run_llm_techniques",
        AsyncMock(return_value=([], None, 0)),
    )
    monkeypatch.setattr(
        node4, "_smart_router_sub_problem",
        lambda _sub_problem, _knowledge: (False, ""),
    )
    monkeypatch.setattr(node4, "llm_call", AsyncMock(side_effect=model_reply))
    baseline = await node4.node_4_reasoning_engine(baseline_state)
    baseline_calls = node4.llm_call.await_count

    assert baseline["combined_answer"]
    assert baseline_calls > optimized_calls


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
def test_high_risk_or_action_tickets_do_not_use_efficient_path(overrides):
    state = {
        "complexity": "medium",
        "ticket_type": "general",
        "required_action": "inform",
        "action_details": {},
    }
    state.update(overrides)

    assert node4._can_use_efficient_answer_path(state) is False
