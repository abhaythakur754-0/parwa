from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.internal_observability import (
    _langfuse_snapshot,
    _load_deepeval_snapshot,
    _number,
    _require_observability_owner,
)


def test_owner_allowlist_fails_closed_and_returns_own_user_id(monkeypatch):
    monkeypatch.delenv("SHOBH_INTERNAL_OBSERVABILITY_OWNER_USER_ID", raising=False)

    with pytest.raises(HTTPException) as exc:
        _require_observability_owner(SimpleNamespace(id="owner-123"))

    assert exc.value.status_code == 403
    assert exc.value.detail["code"] == "OWNER_ALLOWLIST_NOT_CONFIGURED"
    assert exc.value.detail["owner_user_id"] == "owner-123"


def test_owner_allowlist_allows_only_exact_user_id(monkeypatch):
    monkeypatch.setenv("SHOBH_INTERNAL_OBSERVABILITY_OWNER_USER_ID", "owner-123")

    user = SimpleNamespace(id="owner-123")
    assert _require_observability_owner(user) is user

    with pytest.raises(HTTPException) as exc:
        _require_observability_owner(SimpleNamespace(id="tenant-user"))

    assert exc.value.status_code == 403
    assert exc.value.detail["code"] == "PRIVATE_DASHBOARD_FORBIDDEN"


def test_langfuse_snapshot_is_not_configured_without_backend_secrets(monkeypatch):
    for name in ("LANGFUSE_BASE_URL", "LANGFUSE_HOST", "LANGFUSE_SECRET_KEY", "LANGFUSE_PROJECT_ID"):
        monkeypatch.delenv(name, raising=False)

    snapshot = _langfuse_snapshot(days=7)

    assert snapshot["status"] == "not_configured"
    assert snapshot["configured"] is False
    assert snapshot["total_cost"] is None
    assert snapshot["recent_observations"] == []


def test_langfuse_base_url_rejects_plain_http_external_hosts(monkeypatch):
    monkeypatch.setenv("LANGFUSE_BASE_URL", "http://example.com")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "secret")
    monkeypatch.setenv("LANGFUSE_PROJECT_ID", "project")

    snapshot = _langfuse_snapshot(days=7)

    assert snapshot["status"] == "not_configured"
    assert snapshot["configured"] is False


def test_number_rejects_nan_and_infinity():
    assert _number("12.5") == 12.5
    assert _number("not-a-number") is None
    assert _number("NaN") is None
    assert _number("Infinity") is None


def test_deepeval_snapshot_reads_only_summary_counts(tmp_path, monkeypatch):
    run = {
        "test_cases": [
            {"success": True, "input": "private prompt should not be returned"},
            {"success": False, "actual_output": "private output should not be returned"},
            {"success": True},
        ]
    }
    (tmp_path / "test_run_20270101_120000.json").write_text(
        json.dumps(run), encoding="utf-8"
    )
    monkeypatch.setenv("DEEPEVAL_RESULTS_FOLDER", str(tmp_path))

    snapshot = _load_deepeval_snapshot()

    assert snapshot["status"] == "available"
    assert snapshot["available_runs"] == 1
    assert snapshot["latest_run"]["total_cases"] == 3
    assert snapshot["latest_run"]["passed_cases"] == 2
    assert snapshot["latest_run"]["failed_cases"] == 1
    assert "private prompt" not in json.dumps(snapshot)
    assert "private output" not in json.dumps(snapshot)



def test_record_generation_usage_updates_active_observation_without_content():
    from app.core.observability import (
        _ACTIVE_OBSERVATION,
        _SafeObservation,
        record_generation_usage,
    )

    class FakeObservation:
        def __init__(self):
            self.updates = []

        def update(self, **kwargs):
            self.updates.append(kwargs)

    fake = FakeObservation()
    token = _ACTIVE_OBSERVATION.set(_SafeObservation(fake))
    try:
        record_generation_usage(
            model="mistral-small-latest",
            input_tokens=120,
            output_tokens=35,
        )
    finally:
        _ACTIVE_OBSERVATION.reset(token)

    assert fake.updates == [{
        "model": "mistral-small-latest",
        "usage_details": {"input": 120, "output": 35},
    }]
    assert "prompt" not in json.dumps(fake.updates)
    assert "completion" not in json.dumps(fake.updates)


def test_safe_observation_is_a_noop_when_langfuse_is_not_configured(monkeypatch):
    from app.core.observability import safe_observation

    for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL", "LANGFUSE_HOST"):
        monkeypatch.delenv(name, raising=False)

    with safe_observation("shobh.test.operation", metadata={"outcome": "test"}) as span:
        assert span is None


def test_safe_observation_does_not_swallow_pipeline_errors_when_unconfigured(monkeypatch):
    from app.core.observability import safe_observation

    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_BASE_URL", raising=False)
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)

    with pytest.raises(RuntimeError, match="pipeline failure"):
        with safe_observation("shobh.test.operation"):
            raise RuntimeError("pipeline failure")



def test_safe_observation_span_update_errors_are_swallowed():
    from app.core.observability import _SafeObservation

    class BrokenSpan:
        def update(self, **kwargs):
            raise RuntimeError("telemetry backend unavailable")

    # A failing telemetry update must not fail a live support operation.
    _SafeObservation(BrokenSpan()).update(metadata={"outcome": "success"})


def test_safe_observation_generation_records_model_usage_without_io(monkeypatch):
    import sys
    from types import ModuleType
    from app.core.observability import safe_observation

    calls = {}

    class FakeSpan:
        def update(self, **kwargs):
            calls["updates"] = kwargs

    class FakeManager:
        def __enter__(self):
            return FakeSpan()

        def __exit__(self, exc_type, exc, traceback):
            return False

    class FakeClient:
        def start_as_current_observation(self, **kwargs):
            calls["start"] = kwargs
            return FakeManager()

    fake_module = ModuleType("langfuse")
    fake_module.get_client = lambda: FakeClient()
    monkeypatch.setitem(sys.modules, "langfuse", fake_module)
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://langfuse.example")

    with safe_observation(
        "shobh.llm.test",
        as_type="generation",
        model="provider/test-model",
        metadata={"provider": "test"},
    ) as observation:
        observation.update(usage_details={"input": 12, "output": 4, "total": 16})

    assert calls["start"]["as_type"] == "generation"
    assert calls["start"]["model"] == "provider/test-model"
    assert "input" not in calls["start"]
    assert "output" not in calls["start"]
    assert calls["updates"]["usage_details"]["total"] == 16



def test_usage_count_reads_langfuse_v5_usage_details():
    from app.api.internal_observability import _usage_count

    observation = {
        "usageDetails": {
            "input": 128,
            "output": 42,
            "total": 170,
        }
    }
    assert _usage_count(observation, ("input", "inputUsage")) == 128
    assert _usage_count(observation, ("output", "outputUsage")) == 42



def test_safe_base_url_strips_embedded_credentials(monkeypatch):
    from app.api.internal_observability import _safe_base_url

    monkeypatch.setenv(
        "LANGFUSE_BASE_URL",
        "https://operator:super-secret@langfuse.example:3000/base?token=hidden",
    )

    safe_url = _safe_base_url()

    assert safe_url == "https://langfuse.example:3000/base"
    assert "operator" not in safe_url
    assert "super-secret" not in safe_url
    assert "hidden" not in safe_url


def test_observation_labels_never_expose_dynamic_span_suffixes():
    from app.api.internal_observability import _safe_observation_label

    assert _safe_observation_label("shobh.llm.groq:user@example.com") == "LLM generation"
    assert _safe_observation_label("node_1_private_customer_name") == "Pipeline node"
    assert _safe_observation_label("custom-user-input", "GENERATION") == "GENERATION"


def test_deepeval_oversized_latest_file_is_not_reported_as_available(tmp_path, monkeypatch):
    oversized = tmp_path / "test_run_20270101_120000.json"
    oversized.write_bytes(b" " * 5_000_001)
    monkeypatch.setenv("DEEPEVAL_RESULTS_FOLDER", str(tmp_path))

    snapshot = _load_deepeval_snapshot()

    assert snapshot["status"] == "unavailable"
    assert snapshot["available_runs"] == 1
    assert snapshot["latest_run"] is None


def test_graph_interrupt_does_not_get_marked_as_failed():
    # The wrapper uses the exception class name to distinguish LangGraph's
    # pause signal from a genuine node failure before writing error metadata.
    class GraphInterrupt(Exception):
        pass

    from app.core.parwa_pipeline.graph_v2 import _is_graph_interrupt

    assert _is_graph_interrupt(GraphInterrupt()) is True
    assert _is_graph_interrupt(RuntimeError("ordinary failure")) is False



def test_langfuse_partial_failure_does_not_return_partial_cost_snapshot(monkeypatch):
    import httpx

    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://langfuse.example")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "secret")
    monkeypatch.setenv("LANGFUSE_PROJECT_ID", "project-id")
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)

    class FakeResponse:
        def __init__(self, payload=None, status_code=200, url="https://langfuse.example"):
            self._payload = payload or {}
            self.status_code = status_code
            self.request = httpx.Request("GET", url)

        def raise_for_status(self):
            if self.status_code >= 400:
                response = httpx.Response(self.status_code, request=self.request)
                raise httpx.HTTPStatusError("request failed", request=self.request, response=response)

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, *args, **kwargs):
            self.calls = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, **kwargs):
            self.calls += 1
            if url.endswith("/metrics"):
                return FakeResponse({
                    "data": [{"providedModelName": "test-model", "sum_totalCost": 1.25}]
                })
            return FakeResponse(status_code=503, url=url)

    monkeypatch.setattr("app.api.internal_observability.httpx.Client", FakeClient)

    snapshot = _langfuse_snapshot(days=7)

    assert snapshot["status"] == "unavailable"
    assert snapshot["total_cost"] is None
    assert snapshot["cost_by_model"] == []
    assert snapshot["recent_observations"] == []



def test_langfuse_rows_without_valid_cost_report_unknown_not_zero(monkeypatch):
    import httpx

    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://langfuse.example")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "secret")
    monkeypatch.setenv("LANGFUSE_PROJECT_ID", "project-id")
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload
            self.request = httpx.Request("GET", "https://langfuse.example")

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, **kwargs):
            if url.endswith("/metrics"):
                return FakeResponse({
                    "data": [{"providedModelName": "test-model", "sum_totalCost": None}]
                })
            return FakeResponse({"data": []})

    monkeypatch.setattr("app.api.internal_observability.httpx.Client", FakeClient)

    snapshot = _langfuse_snapshot(days=7)

    assert snapshot["status"] == "connected"
    assert snapshot["cost_by_model"] == []
    assert snapshot["total_cost"] is None
    assert snapshot["cost_data_complete"] is False


def test_pipeline_observation_metadata_excludes_tenant_and_ticket_identifiers():
    from app.core.parwa_pipeline.graph_v2 import _pipeline_observation_metadata

    metadata = _pipeline_observation_metadata({
        "tenant_id": "tenant-private-123",
        "ticket_id": "ticket-private-456",
        "variant_tier": "standard",
    })

    assert metadata == {"variant": "standard"}
    assert "tenant-private-123" not in json.dumps(metadata)
    assert "ticket-private-456" not in json.dumps(metadata)



def test_cost_summary_withholds_total_when_any_model_cost_is_missing():
    from app.api.internal_observability import _summarize_cost_rows

    model_costs, total_cost, complete, warning = _summarize_cost_rows([
        {"providedModelName": "model-a", "sum_totalCost": 0.25},
        {"providedModelName": "model-b", "sum_totalCost": None},
    ])

    assert model_costs == [{"model": "model-a", "cost": 0.25}]
    assert total_cost is None
    assert complete is False
    assert warning and "incomplete" in warning


def test_cost_summary_withholds_total_when_metrics_row_limit_is_reached():
    from app.api.internal_observability import _summarize_cost_rows

    rows = [
        {"providedModelName": f"model-{index}", "sum_totalCost": 0.01}
        for index in range(100)
    ]
    model_costs, total_cost, complete, warning = _summarize_cost_rows(rows, row_limit=100)

    assert len(model_costs) == 100
    assert total_cost is None
    assert complete is False
    assert warning and "100-row limit" in warning


def test_cost_summary_reports_zero_only_for_a_complete_empty_result():
    from app.api.internal_observability import _summarize_cost_rows

    model_costs, total_cost, complete, warning = _summarize_cost_rows([])

    assert model_costs == []
    assert total_cost == 0.0
    assert complete is True
    assert warning is None
