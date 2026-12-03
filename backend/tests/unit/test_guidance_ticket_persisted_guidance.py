"""Guidance-ticket route may reuse only guidance persisted for its tenant."""

import pytest


@pytest.mark.asyncio
async def test_guidance_ticket_uses_persisted_guidance_when_endpoint_omits_text(monkeypatch):
    from app.core.escalation_vault.vault_manager import VaultManager
    from app.core.escalation_vault.guidance_ticket_flow import create_guidance_ticket

    async def fake_get_escalation(escalation_id, tenant_id=None):
        assert escalation_id == "esc-001"
        assert tenant_id == "tenant-a"
        return {
            "escalation_id": escalation_id,
            "tenant_id": "tenant-a",
            "human_guidance": "Refund the customer within three business days.",
            "quality_score": 0.4,
            "original_query": "Where is my refund?",
            "reprocess_status": "done",
        }

    monkeypatch.setattr(
        VaultManager, "get_escalation", staticmethod(fake_get_escalation)
    )
    result = await create_guidance_ticket("esc-001", tenant_id="tenant-a")

    assert result["success"] is False
    assert result["error"].startswith("Escalation already has a completed")


@pytest.mark.asyncio
async def test_guidance_ticket_rejects_missing_saved_guidance(monkeypatch):
    from app.core.escalation_vault.vault_manager import VaultManager
    from app.core.escalation_vault.guidance_ticket_flow import create_guidance_ticket

    async def fake_get_escalation(escalation_id, tenant_id=None):
        return {
            "escalation_id": escalation_id,
            "tenant_id": tenant_id,
            "human_guidance": "",
            "reprocess_status": "pending",
        }

    monkeypatch.setattr(
        VaultManager, "get_escalation", staticmethod(fake_get_escalation)
    )
    result = await create_guidance_ticket("esc-002", tenant_id="tenant-a")

    assert result["success"] is False
    assert result["crm_push"]["reason"] == "invalid_guidance"
    assert "No saved human guidance" in result["error"]
