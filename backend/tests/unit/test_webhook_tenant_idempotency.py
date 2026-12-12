"""Generic webhook event IDs are deduplicated within, not across, tenants."""

from sqlalchemy import create_engine, func, inspect, text
from sqlalchemy.orm import sessionmaker

from app.services import webhook_service
from database.models.webhook_event import WebhookEvent


def test_same_provider_event_id_can_be_processed_for_two_tenants(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    WebhookEvent.__table__.create(engine)
    session_factory = sessionmaker(bind=engine)
    dispatched = []

    monkeypatch.setattr(webhook_service, "SessionLocal", session_factory)
    monkeypatch.setattr(
        webhook_service,
        "_dispatch_celery_task",
        lambda company_id, event_id, provider: dispatched.append((company_id, event_id, provider)),
    )

    tenant_a = webhook_service.process_webhook(
        "tenant-a", "PADDLE", "evt_shared_123", "payment.completed", {"amount": 100},
    )
    tenant_b = webhook_service.process_webhook(
        "tenant-b", "paddle", "evt_shared_123", "payment.completed", {"amount": 200},
    )
    duplicate_a = webhook_service.process_webhook(
        "tenant-a", "paddle", "evt_shared_123", "payment.completed", {"amount": 100},
    )

    db = session_factory()
    try:
        count = db.query(func.count(WebhookEvent.id)).scalar()
        rows = db.query(WebhookEvent).order_by(WebhookEvent.company_id).all()
    finally:
        db.close()
        engine.dispose()

    assert tenant_a["duplicate"] is False
    assert tenant_b["duplicate"] is False
    assert tenant_a["id"] != tenant_b["id"]
    assert duplicate_a["duplicate"] is True
    assert duplicate_a["id"] == tenant_a["id"]
    assert count == 2
    assert [row.company_id for row in rows] == ["tenant-a", "tenant-b"]


def test_migration_replaces_global_webhook_unique_index_with_tenant_scope():
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration_path = (
        Path(__file__).resolve().parents[2]
        / "database" / "alembic" / "versions"
        / "057_webhook_tenant_idempotency.py"
    )
    spec = importlib.util.spec_from_file_location("migration_057", migration_path)
    migration = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[spec.name] = migration
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE webhook_events ("
            "id VARCHAR(36) PRIMARY KEY, company_id VARCHAR(36), "
            "provider VARCHAR(50), event_id VARCHAR(255))"
        ))
        connection.execute(text(
            "CREATE UNIQUE INDEX ix_webhook_events_provider_event_id "
            "ON webhook_events (provider, event_id)"
        ))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        indexes = inspect(connection).get_indexes("webhook_events")

    assert any(
        index.get("name") == "ix_webhook_events_company_provider_event_id"
        and index.get("unique")
        and index.get("column_names") == ["company_id", "provider", "event_id"]
        for index in indexes
    )
    assert not any(index.get("name") == "ix_webhook_events_provider_event_id" for index in indexes)
    engine.dispose()


def test_migration_also_replaces_a_named_unique_constraint():
    import importlib.util
    from pathlib import Path
    import sys

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration_path = (
        Path(__file__).resolve().parents[2]
        / "database" / "alembic" / "versions"
        / "057_webhook_tenant_idempotency.py"
    )
    spec = importlib.util.spec_from_file_location("migration_057_constraint", migration_path)
    migration = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = migration
    spec.loader.exec_module(migration)

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE webhook_events ("
            "id VARCHAR(36) PRIMARY KEY, company_id VARCHAR(36), "
            "provider VARCHAR(50), event_id VARCHAR(255), "
            "CONSTRAINT uq_webhook_provider_event_id UNIQUE (provider, event_id))"
        ))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
        indexes = inspect(connection).get_indexes("webhook_events")
        constraints = inspect(connection).get_unique_constraints("webhook_events")

    assert any(
        index.get("name") == "ix_webhook_events_company_provider_event_id"
        and index.get("unique")
        and index.get("column_names") == ["company_id", "provider", "event_id"]
        for index in indexes
    )
    assert not any(
        constraint.get("name") == "uq_webhook_provider_event_id"
        for constraint in constraints
    )
    engine.dispose()
