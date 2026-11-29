"""Regression tests for truthful, tenant-scoped integration disconnect states."""

from types import SimpleNamespace

import pytest

from app.exceptions import ValidationError
from app.services.integration_service import (
    CONNECTED_STATUSES,
    IntegrationService,
    STATUS_ACTIVE,
    STATUS_DISCONNECTED,
    STATUS_DISCONNECT_PENDING,
    STATUS_REVOCATION_FAILED,
)


class _Query:
    def __init__(self, row):
        self.row = row
        self.filters = []

    def filter(self, *conditions):
        self.filters.extend(conditions)
        return self

    def first(self):
        return self.row


class _DB:
    def __init__(self, row):
        self.row = row
        self.query_obj = None
        self.flush_count = 0
        self.deleted = None

    def query(self, _model):
        self.query_obj = _Query(self.row)
        return self.query_obj

    def flush(self):
        self.flush_count += 1

    def delete(self, row):
        self.deleted = row


def _integration(**overrides):
    values = {
        "id": "integration-1",
        "company_id": "company-1",
        "integration_type": "hubspot",
        "name": "HubSpot",
        "status": STATUS_ACTIVE,
        "settings": '{"auth_type":"oauth"}',
        "credentials_encrypted": "encrypted-secret",
        "error_message": None,
        "updated_at": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_begin_disconnect_disables_connection_and_identifies_superglue():
    row = _integration()
    db = _DB(row)
    result = IntegrationService(db).begin_disconnect(row.id, row.company_id)

    assert result["status"] == STATUS_DISCONNECT_PENDING
    assert result["is_superglue_managed"] is True
    assert row.status == STATUS_DISCONNECT_PENDING
    assert len(db.query_obj.filters) == 1
    assert "integrations.id" in str(db.query_obj.filters[0])
    assert "integrations.company_id" in str(db.query_obj.filters[0])
    assert db.flush_count == 1


def test_begin_disconnect_is_tenant_scoped_and_missing_row_is_not_found():
    db = _DB(None)
    result = IntegrationService(db).begin_disconnect("integration-1", "other-company")

    assert result is None
    assert len(db.query_obj.filters) == 1


def test_revocation_failure_keeps_connection_disabled_for_retry():
    row = _integration()
    service = IntegrationService(_DB(row))

    service.begin_disconnect(row.id, row.company_id)
    assert service.mark_disconnect_failed(row.id, row.company_id, "provider revoke failed")

    assert row.status == STATUS_REVOCATION_FAILED
    assert row.credentials_encrypted == "encrypted-secret"
    assert row.status not in CONNECTED_STATUSES


def test_disconnected_state_clears_credentials_only_after_pending():
    row = _integration(status=STATUS_DISCONNECT_PENDING)
    service = IntegrationService(_DB(row))

    assert service.mark_disconnected(row.id, row.company_id)

    assert row.status == STATUS_DISCONNECTED
    assert row.credentials_encrypted is None
    assert row.error_message is None


def test_disconnected_transition_rejects_unverified_source_state():
    row = _integration(status=STATUS_ACTIVE)
    service = IntegrationService(_DB(row))

    with pytest.raises(ValidationError):
        service.mark_disconnected(row.id, row.company_id)

    assert row.status == STATUS_ACTIVE
    assert row.credentials_encrypted == "encrypted-secret"


def test_hard_delete_requires_disconnected_state_and_cleared_credentials():
    row = _integration()
    service = IntegrationService(_DB(row))

    with pytest.raises(ValidationError):
        service.delete_integration(row.id, row.company_id)


def test_hard_delete_succeeds_after_verified_disconnect():
    row = _integration(status=STATUS_DISCONNECTED, credentials_encrypted=None)
    db = _DB(row)

    assert IntegrationService(db).delete_integration(row.id, row.company_id)
    assert db.deleted is row




def test_failed_disconnect_cannot_be_reactivated_or_recredentialed_by_update():
    row = _integration(status=STATUS_REVOCATION_FAILED)
    service = IntegrationService(_DB(row))

    with pytest.raises(ValidationError):
        service.update_integration(
            row.id,
            row.company_id,
            {"status": STATUS_ACTIVE},
        )

    with pytest.raises(ValidationError):
        service.update_integration(
            row.id,
            row.company_id,
            {"credentials_encrypted": {"api_key": "new-key"}},
        )

    assert row.status == STATUS_REVOCATION_FAILED
    assert row.credentials_encrypted == "encrypted-secret"


def test_disconnected_or_failed_integrations_cannot_be_retested_to_active():
    row = _integration(status=STATUS_REVOCATION_FAILED)
    service = IntegrationService(_DB(row))

    with pytest.raises(ValidationError):
        service.test_integration(row.id, row.company_id)

    assert row.status == STATUS_REVOCATION_FAILED
