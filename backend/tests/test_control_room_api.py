from fastapi import Response

from app.api.control_room import _ledger_unavailable


class FakeDB:
    def __init__(self):
        self.rolled_back = False

    def rollback(self):
        self.rolled_back = True


def test_overview_marks_query_failure_as_unknown_not_zero():
    response = Response()
    db = FakeDB()
    payload = _ledger_unavailable(response, db, "overview")

    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "no-store"
    assert db.rolled_back is True
    assert payload["access_scope"] == "platform_owner"
    assert payload["telemetry_status"] == "unavailable"
    assert payload["counts"] is None
    assert payload["total_runs_7d"] is None
    assert payload["mutations_enabled"] is False


def test_operations_marks_unknown_rows_not_empty_rows():
    response = Response()
    payload = _ledger_unavailable(response, FakeDB(), "operations")

    assert response.status_code == 503
    assert payload["items"] is None
    assert payload["total"] is None


def test_run_detail_marks_unknown_run_not_missing_run():
    response = Response()
    payload = _ledger_unavailable(response, FakeDB(), "run")

    assert response.status_code == 503
    assert payload["run"] is None
    assert payload["events"] is None
