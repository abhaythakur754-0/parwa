"""Regression tests for runtime credential defaults and overrides."""

import importlib
import sys
from pathlib import Path

import pytest


_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS_DIR = _REPO_ROOT / "scripts"
for _path in (str(_REPO_ROOT), str(_SCRIPTS_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)


def test_backend_client_uses_runtime_default_without_environment_credentials(monkeypatch):
    monkeypatch.delenv("SUPERGLUE_API_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("SUPERGLUE_LLM_API_KEY", raising=False)

    from app.core import superglue_client

    client = importlib.reload(superglue_client)
    url, token = client._get_config()
    assert url == client.DEFAULT_SUPERGLUE_URL
    assert token == ""
    assert client.is_configured() is False
    assert client._get_llm_key() == ""


def test_superglue_environment_values_override_runtime_defaults(monkeypatch):
    from app.core import superglue_client

    monkeypatch.setenv("SUPERGLUE_API_URL", "https://override.example/sgapi")
    monkeypatch.setenv("SUPERGLUE_AUTH_TOKEN", "override-test-token")
    assert superglue_client._get_config() == (
        "https://override.example/sgapi",
        "override-test-token",
    )


def test_tool_factory_refuses_requests_without_environment_token(monkeypatch):
    monkeypatch.delenv("SUPERGLUE_AUTH_TOKEN", raising=False)

    import tool_factory

    factory = importlib.reload(tool_factory)
    assert factory.SUPERGLUE_TOKEN == ""
    with pytest.raises(RuntimeError, match="SUPERGLUE_AUTH_TOKEN is required"):
        factory.api_request("GET", "/v1/tools")


def test_self_extension_llm_key_has_no_source_fallback(monkeypatch):
    monkeypatch.delenv("SUPERGLUE_LLM_API_KEY", raising=False)

    import self_extension_loop

    loop = importlib.reload(self_extension_loop)
    assert loop.LLM_KEY == ""


def test_remote_builder_requires_runtime_key_and_accepts_environment_override(monkeypatch):
    monkeypatch.delenv("BUILDER_API_KEY", raising=False)

    from app.core import remote_builder_client

    builder = importlib.reload(remote_builder_client)
    with pytest.raises(RuntimeError, match="BUILDER_API_KEY is required"):
        builder._builder_headers()

    monkeypatch.setenv("BUILDER_API_KEY", "test-builder-key")
    assert builder._builder_headers()["X-API-Key"] == "test-builder-key"


def test_production_e2e_script_reads_builder_key_from_environment(monkeypatch):
    monkeypatch.delenv("BUILDER_API_KEY", raising=False)

    import production_e2e_test

    script = importlib.reload(production_e2e_test)
    assert script.BUILDER_KEY == ""



def test_tool_factory_and_self_extension_use_the_configured_superglue_stack(monkeypatch):
    monkeypatch.delenv("SUPERGLUE_API_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("SUPERGLUE_LLM_URL", raising=False)
    monkeypatch.delenv("SUPERGLUE_LLM_API_KEY", raising=False)

    from app.core import superglue_client
    import tool_factory
    import self_extension_loop

    client = importlib.reload(superglue_client)
    factory = importlib.reload(tool_factory)
    extension = importlib.reload(self_extension_loop)

    assert client.DEFAULT_SUPERGLUE_URL == ""
    assert factory.SUPERGLUE_URL == ""
    assert extension.LLM_URL == client._get_llm_url() == ""
    assert extension.LLM_KEY == ""


def test_live_integration_workflow_uses_explicit_superglue_secret():
    workflow = (_REPO_ROOT / ".github/workflows/integration-sandbox.yml").read_text(
        encoding="utf-8"
    )
    assert "SUPERGLUE_API_URL: ${{ secrets.SUPERGLUE_API_URL }}" in workflow
    assert "preview-chat-98e04084" not in workflow


def test_tool_factory_refuses_missing_or_insecure_endpoint_before_sending_token(monkeypatch):
    import tool_factory

    monkeypatch.setenv("SUPERGLUE_AUTH_TOKEN", "synthetic-service-token")
    monkeypatch.delenv("SUPERGLUE_API_URL", raising=False)
    factory = importlib.reload(tool_factory)
    with pytest.raises(RuntimeError, match="SUPERGLUE_API_URL"):
        factory.api_request("GET", "/v1/tools")

    monkeypatch.setenv("SUPERGLUE_API_URL", "http://remote.example.test/sgapi")
    factory = importlib.reload(tool_factory)
    with pytest.raises(RuntimeError, match="secure HTTPS"):
        factory.api_request("GET", "/v1/tools")

    monkeypatch.setenv("SUPERGLUE_API_URL", "http://127.0.0.1:9000/sgapi")
    factory = importlib.reload(tool_factory)
    assert factory.SUPERGLUE_URL == "http://127.0.0.1:9000/sgapi"
