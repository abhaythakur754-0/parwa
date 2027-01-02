"""Shared helpers for safe, explicit integration-readiness reporting."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


def classify_http_probe_status(status_code: int) -> dict[str, Any]:
    """Distinguish HTTP reachability from authorization and application health.

    Any valid HTTP response proves the server responded. A 401/403 therefore
    means reachable but denied, not offline. Server-side 5xx responses prove
    reachability while still indicating an unhealthy service response.
    """
    if isinstance(status_code, bool) or not isinstance(status_code, int) or not 100 <= status_code <= 599:
        raise ValueError("status_code must be a valid HTTP status code")

    if status_code < 400:
        classification = "http_success" if status_code < 300 else "redirect"
        healthy = True
    elif status_code < 500:
        classification = "access_denied" if status_code in (401, 403) else "client_error"
        healthy = True
    else:
        classification = "server_error"
        healthy = False

    return {
        "status_code": status_code,
        "reachable": True,
        "healthy": healthy,
        "classification": classification,
    }


def write_crm_analyser_report(
    output_dir: str | Path,
    report: dict[str, Any],
    timestamp: int | None = None,
) -> Path:
    """Write a timestamped CRM report for both successful and failed attempts."""
    if not isinstance(report, dict):
        raise TypeError("report must be a dictionary")

    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time()) if timestamp is None else int(timestamp)
    report_path = destination / f"crm_analyser_live_{stamp}.json"
    report_path.write_text(
        json.dumps(report, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    return report_path
