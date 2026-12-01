"""The production vault poller must not flood logs while fail-closed."""
import asyncio

from app.core.escalation_vault import vault_manager


def test_missing_vault_configuration_is_logged_once(monkeypatch, caplog):
    vault_manager._vault_configuration_error_logged = False

    def unavailable():
        raise RuntimeError(
            "Production escalation vault requires SUPABASE_URL and a valid "
            "SUPABASE_SERVICE_ROLE_KEY; refusing in-memory fallback."
        )

    monkeypatch.setattr(vault_manager, "get_vault_db", unavailable)

    async def poll_repeatedly():
        return [
            await vault_manager.VaultManager.get_pending_resumes(f"tenant-{index}")
            for index in range(5)
        ]

    results = asyncio.run(poll_repeatedly())

    assert results == [[], [], [], [], []]
    assert caplog.text.count("Durable escalation vault is unavailable") == 1
    assert "SUPABASE_SERVICE_ROLE_KEY" in caplog.text
