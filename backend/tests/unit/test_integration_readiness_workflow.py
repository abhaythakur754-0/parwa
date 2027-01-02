from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from integration_readiness import classify_http_probe_status, write_crm_analyser_report  # noqa: E402


@pytest.mark.parametrize(
    ("status_code", "classification", "healthy"),
    [
        (200, "http_success", True),
        (302, "redirect", True),
        (403, "access_denied", True),
        (404, "client_error", True),
        (503, "server_error", False),
    ],
)
def test_http_probe_distinguishes_reachability_from_authorization(
    status_code: int, classification: str, healthy: bool
) -> None:
    result = classify_http_probe_status(status_code)
    assert result == {
        "status_code": status_code,
        "reachable": True,
        "healthy": healthy,
        "classification": classification,
    }


@pytest.mark.parametrize("invalid_status", [0, 99, 600, True, "403", None])
def test_http_probe_rejects_invalid_status_codes(invalid_status) -> None:
    with pytest.raises(ValueError):
        classify_http_probe_status(invalid_status)


def test_crm_failure_report_is_persisted_for_summary_and_artifact(tmp_path: Path) -> None:
    report = {
        "success": False,
        "passed": False,
        "stage": "analysis_request_or_response",
        "error": "HTTP Error 403: Forbidden",
    }
    path = write_crm_analyser_report(tmp_path, report, timestamp=12345)
    assert path.name == "crm_analyser_live_12345.json"
    assert json.loads(path.read_text(encoding="utf-8")) == report


def _workflow_step(workflow: str, name: str) -> str:
    marker = f"      - name: {name}"
    start = workflow.index(marker)
    next_step = workflow.find("      - name: ", start + len(marker))
    return workflow[start:] if next_step < 0 else workflow[start:next_step]


def test_live_service_checks_are_independent_of_prior_crm_failure() -> None:
    workflow_path = REPO_ROOT / ".github" / "workflows" / "integration-sandbox.yml"
    workflow = workflow_path.read_text(encoding="utf-8")

    assert "if: always()" in _workflow_step(workflow, "Set up Python 3.12")
    assert "if: always() && env.PARWA_PROVIDER_ONLY != 'true'" in _workflow_step(
        workflow, "Verify Superglue systems, tools and authentication methods"
    )
    assert "if: always()" in _workflow_step(
        workflow, "Install PARWA backend integration test dependencies"
    )
    assert "if: always()" in _workflow_step(
        workflow, "Run live PARWA-to-Superglue backend connection lifecycle"
    )
