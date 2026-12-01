"""Security tests for the opt-in live Gmail read-only smoke tool."""

import importlib.util
from pathlib import Path

import pytest


def _load_script():
    path = Path(__file__).resolve().parents[2] / "scripts" / "superglue_gmail_read_smoke.py"
    spec = importlib.util.spec_from_file_location("superglue_gmail_read_smoke", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tool(method="GET", system_id="gmail", url="https://gmail.googleapis.com/gmail/v1/users/me/messages"):
    return {
        "id": "gmail-read-latest",
        "archived": False,
        "inputSchema": {"type": "object", "properties": {}, "required": []},
        "steps": [
            {
                "id": "list_messages",
                "config": {
                    "type": "request",
                    "method": method,
                    "url": url,
                    "systemId": system_id,
                },
            }
        ],
    }


def test_accepts_only_a_get_request_to_the_gmail_provider():
    script = _load_script()
    script.validate_gmail_read_tool(_tool())


def test_allows_transform_steps_but_requires_a_gmail_get():
    script = _load_script()
    tool = _tool()
    tool["steps"].insert(0, {
        "id": "shape_result",
        "config": {"type": "transform", "transformCode": "(sourceData) => sourceData"},
    })
    script.validate_gmail_read_tool(tool)


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_rejects_mutating_http_methods(method):
    script = _load_script()
    with pytest.raises(ValueError, match="GET requests only"):
        script.validate_gmail_read_tool(_tool(method=method))


def test_rejects_requests_for_another_system():
    script = _load_script()
    with pytest.raises(ValueError, match="Gmail system"):
        script.validate_gmail_read_tool(_tool(system_id="slack"))


def test_rejects_non_gmail_hosts_and_plain_http():
    script = _load_script()
    with pytest.raises(ValueError, match="gmail.googleapis.com"):
        script.validate_gmail_read_tool(_tool(url="https://example.com/messages"))
    with pytest.raises(ValueError, match="gmail.googleapis.com"):
        script.validate_gmail_read_tool(_tool(url="http://gmail.googleapis.com/messages"))


def test_rejects_a_tool_without_provider_request_steps():
    script = _load_script()
    tool = _tool()
    tool["steps"] = [{"id": "shape", "config": {"type": "transform", "transformCode": "(x) => x"}}]
    with pytest.raises(ValueError, match="no provider request"):
        script.validate_gmail_read_tool(tool)


def test_rejects_required_inputs_for_the_fixed_smoke_tool():
    script = _load_script()
    tool = _tool()
    tool["inputSchema"]["required"] = ["query"]
    with pytest.raises(ValueError, match="without required input fields"):
        script.validate_gmail_read_tool(tool)


def test_rejects_archived_or_missing_tool():
    script = _load_script()
    with pytest.raises(ValueError, match="missing or archived"):
        script.validate_gmail_read_tool({"archived": True, "steps": []})
    with pytest.raises(ValueError, match="missing or archived"):
        script.validate_gmail_read_tool(None)
