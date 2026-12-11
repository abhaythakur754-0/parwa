#!/usr/bin/env python3
"""Live PARWA → Superglue connection API test using disposable synthetic providers.

This deliberately exercises PARWA's own router and database persistence, not
only the direct Superglue REST API. It uses httpbin read-only endpoints and
synthetic credentials; it never uses customer accounts or Builder Agent credits.
"""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

required = ("SUPERGLUE_API_URL", "SUPERGLUE_AUTH_TOKEN", "SUPERGLUE_ARCHIVE_INGEST_TOKEN", "SUPERGLUE_ARCHIVE_READ_TOKEN", "DATA_ENCRYPTION_KEY")
missing = [name for name in required if not os.environ.get(name, "").strip()]
if missing:
    raise SystemExit("Missing required test configuration: " + ", ".join(missing))

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

# Import every model so Base.metadata.create_all sees all app tables.
from database.models import *  # noqa: F401,F403,E402
from database.base import Base, SessionLocal, engine, init_db
from database.models.core import Company, User
from database.models.integration import Integration
from app.api.superglue_systems import router, get_current_user, get_db
from app.core import superglue_client


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> None:
    archive_only = "--archive-only" in sys.argv
    require(superglue_client.is_configured(), "Superglue client did not load the configured service credentials")
    require(
        os.environ["SUPERGLUE_API_URL"].startswith("https://"),
        "Live Superglue endpoint must use HTTPS",
    )

    init_db()
    company_a = str(uuid.uuid4())
    company_b = str(uuid.uuid4())
    user_a_id = str(uuid.uuid4())
    user_b_id = str(uuid.uuid4())

    db = SessionLocal()
    try:
        db.add_all([
            Company(
                id=company_a,
                name="PARWA Live Integration Test A",
                industry="ecommerce",
                subscription_tier="growth",
                mode="shadow",
            ),
            Company(
                id=company_b,
                name="PARWA Live Integration Test B",
                industry="ecommerce",
                subscription_tier="growth",
                mode="shadow",
            ),
            User(
                id=user_a_id,
                company_id=company_a,
                email=f"parwa-live-integration-a-{user_a_id[:8]}@parwa.test",
                password_hash="unused-live-integration-test-hash",
                full_name="PARWA Integration Test A",
                role="owner",
                is_active=True,
                is_verified=True,
            ),
            User(
                id=user_b_id,
                company_id=company_b,
                email=f"parwa-live-integration-b-{user_b_id[:8]}@parwa.test",
                password_hash="unused-live-integration-test-hash",
                full_name="PARWA Integration Test B",
                role="owner",
                is_active=True,
                is_verified=True,
            ),
        ])
        db.commit()
    finally:
        db.close()

    user_holder = {
        "user": SimpleNamespace(id=user_a_id, company_id=company_a, role="owner"),
    }

    def db_dependency():
        session = SessionLocal()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user_holder["user"]
    app.dependency_overrides[get_db] = db_dependency

    created_systems: list[tuple[str, str]] = []
    client = TestClient(app)
    client.__enter__()  # Keep one ASGI event loop alive across the whole lifecycle test.
    try:
        # The catalogue must explicitly identify unavailable OAuth providers.
        catalog_response = client.get("/api/superglue/systems/catalog")
        require(catalog_response.status_code == 200, "Provider catalog endpoint failed")
        catalog = {item["id"]: item for item in catalog_response.json()["systems"]}
        for provider in ("gmail", "salesforce", "zoho"):
            require(
                provider in catalog and catalog[provider]["connection_supported"] is False,
                f"{provider} OAuth provider was not explicitly marked unsupported",
            )
        print("PASS: provider catalogue explicitly blocks unavailable managed OAuth")

        # SSRF / cross-host test URLs must be rejected before creating remote or local state.
        invalid_id = "parwa-invalid-host-" + uuid.uuid4().hex[:10]
        invalid_response = client.post("/api/superglue/systems", json={
            "system_id": invalid_id,
            "name": "PARWA invalid-host probe",
            "url": "https://httpbin.org",
            "credentials": {"api_key": "synthetic-invalid-host-key"},
            "metadata": {
                "custom_provider": True,
                "auth_type": "bearer",
                "test_url": "https://example.com/",
            },
        })
        require(invalid_response.status_code == 422, "Cross-host custom provider test URL was not rejected")
        print("PASS: custom provider test URL must stay on its configured host")

        # Happy path through PARWA API → DB encryption → Superglue → read-only HTTP test.
        good_id = "parwa-live-good-" + uuid.uuid4().hex[:12]
        good_secret = "parwa-live-secret-" + uuid.uuid4().hex
        created_systems.append((company_a, good_id))
        create_response = client.post("/api/superglue/systems", json={
            "system_id": good_id,
            "name": "PARWA disposable HTTP test provider",
            "url": "https://httpbin.org",
            "credentials": {"api_key": good_secret},
            "metadata": {
                "custom_provider": True,
                "auth_type": "bearer",
                "test_url": "https://httpbin.org/headers",
                "is_crm": False,
            },
        })
        require(create_response.status_code == 201, f"PARWA provider creation failed: HTTP {create_response.status_code}")
        require(good_secret not in create_response.text, "Creation response leaked a provider secret")

        stored = SessionLocal()
        try:
            row = stored.query(Integration).filter(
                Integration.company_id == company_a,
                Integration.integration_type == good_id,
            ).first()
            require(row is not None, "PARWA did not persist the integration row")
            require(bool(row.credentials_encrypted), "Provider credentials were not stored encrypted")
            require(good_secret not in str(row.credentials_encrypted), "Plaintext provider secret found in database storage")
            require(row.status == "pending", "New provider should remain pending until a provider test succeeds")
        finally:
            stored.close()
        print("PASS: PARWA persists provider metadata and does not store the API key as plaintext")

        test_response = client.post(f"/api/superglue/systems/{good_id}/test")
        require(test_response.status_code == 200, f"Provider verification endpoint failed: HTTP {test_response.status_code}")
        test_result = test_response.json()
        print(
            "Live provider test result: "
            + str({
                "works": test_result.get("works"),
                "status_code": test_result.get("status_code"),
                "message": test_result.get("message"),
            })
        )
        require(test_result.get("works") is True, "Live provider credential test did not succeed: " + str(test_result.get("message", "")))
        require(good_secret not in test_response.text, "Provider test response leaked a provider secret")

        verify_response = client.post(f"/api/superglue/systems/{good_id}/verify")
        require(verify_response.status_code == 200 and verify_response.json().get("verified") is True,
                "PARWA verify endpoint did not confirm the provider after a successful test")

        detail_response = client.get(f"/api/superglue/systems/{good_id}")
        require(detail_response.status_code == 200, "Connected provider could not be reloaded")
        require(good_secret not in detail_response.text, "Provider detail response leaked a provider secret")
        require(detail_response.json().get("credentials") == {}, "Provider detail response exposed credential fields")

        list_response = client.get("/api/superglue/systems")
        require(list_response.status_code == 200, "Connected-provider list endpoint failed")
        listed = list_response.json().get("systems", [])
        good_record = next((item for item in listed if item.get("id") == good_id), None)
        require(good_record is not None, "Connected provider was missing from the tenant's integration list")
        require((good_record.get("metadata") or {}).get("local_status") == "verified",
                "Dashboard status did not reflect successful provider verification")
        require(good_secret not in list_response.text, "Provider list response leaked a provider secret")
        print("PASS: PARWA backend creates, tests, verifies, reloads and lists a live custom REST provider")

        if not archive_only:
                # A different authenticated tenant must not see, verify, or delete tenant A's provider.
                user_holder["user"] = SimpleNamespace(id=user_b_id, company_id=company_b, role="owner")
                other_list = client.get("/api/superglue/systems")
                require(other_list.status_code == 200, "Second tenant could not list its providers")
                require(not any(item.get("id") == good_id for item in other_list.json().get("systems", [])),
                        "Second tenant saw another tenant's provider")
                other_detail = client.get(f"/api/superglue/systems/{good_id}")
                require(other_detail.status_code == 404, "Second tenant could read another tenant's provider")
                other_delete = client.delete(f"/api/superglue/systems/{good_id}")
                require(other_delete.status_code == 404, "Second tenant could delete another tenant's provider")
                user_holder["user"] = SimpleNamespace(id=user_a_id, company_id=company_a, role="owner")
                still_connected = client.get(f"/api/superglue/systems/{good_id}")
                require(still_connected.status_code == 200, "Cross-tenant delete attempt affected the owning tenant")
                print("PASS: PARWA API blocks cross-tenant listing, reading and deletion")

        if not archive_only:
                # An upstream 401 must never be marked connected or verified.
                bad_id = "parwa-live-401-" + uuid.uuid4().hex[:12]
                created_systems.append((company_a, bad_id))
                bad_response = client.post("/api/superglue/systems", json={
                    "system_id": bad_id,
                    "name": "PARWA disposable rejected-provider probe",
                    "url": "https://httpbin.org",
                    "credentials": {"api_key": "synthetic-invalid-provider-key"},
                    "metadata": {
                        "custom_provider": True,
                        "auth_type": "bearer",
                        "test_url": "https://httpbin.org/status/401",
                        "is_crm": False,
                    },
                })
                require(bad_response.status_code == 201, "Could not create the synthetic 401 test provider")
                bad_test = client.post(f"/api/superglue/systems/{bad_id}/test")
                require(bad_test.status_code == 200, "401 provider test endpoint returned an API error")
                require(bad_test.json().get("works") is False, "Upstream 401 was incorrectly reported as a successful connection")
                bad_verify = client.post(f"/api/superglue/systems/{bad_id}/verify")
                require(bad_verify.status_code == 200 and bad_verify.json().get("verified") is False,
                        "Provider with an upstream 401 was incorrectly marked verified")
                print("PASS: upstream HTTP 401 is rejected and never marked verified")

        # Disconnect both providers through PARWA. This must revoke the remote System
        # first and only then remove local connection records.
        system_ids_to_disconnect = (good_id,) if archive_only else (bad_id, good_id)
        for system_id in system_ids_to_disconnect:
            delete_response = client.delete(f"/api/superglue/systems/{system_id}")
            try:
                delete_payload = delete_response.json()
            except ValueError:
                delete_payload = {}
            print(
                "PARWA disconnect result: "
                + str({
                    "provider_id": system_id,
                    "http_status": delete_response.status_code,
                    "success": delete_payload.get("success"),
                    "detail": str(delete_payload.get("detail", ""))[:180],
                })
            )
            require(delete_response.status_code == 200 and delete_payload.get("success") is True,
                    f"PARWA disconnect failed for disposable provider {system_id}")
            missing_response = client.get(f"/api/superglue/systems/{system_id}")
            require(missing_response.status_code == 404, f"PARWA still exposed {system_id} after disconnect")
        print("PASS: PARWA disconnect revokes Superglue systems and removes local connection records")

    finally:
        # Best-effort cleanup if an earlier assertion stopped the test.
        user_holder["user"] = SimpleNamespace(id=user_a_id, company_id=company_a, role="owner")
        for tenant_id, system_id in reversed(created_systems):
            try:
                client.delete(f"/api/superglue/systems/{system_id}")
            except Exception:
                pass
            try:
                asyncio.run(superglue_client.delete_system(system_id, tenant_id=tenant_id))
            except Exception:
                pass
        client.__exit__(None, None, None)
        app.dependency_overrides.clear()

        cleanup_db = SessionLocal()
        try:
            cleanup_db.query(Integration).filter(
                Integration.company_id.in_([company_a, company_b]),
            ).delete(synchronize_session=False)
            cleanup_db.query(User).filter(User.id.in_([user_a_id, user_b_id])).delete(synchronize_session=False)
            cleanup_db.query(Company).filter(Company.id.in_([company_a, company_b])).delete(synchronize_session=False)
            cleanup_db.commit()
        finally:
            cleanup_db.close()
        engine.dispose()

    print("PASS: live PARWA → Superglue API lifecycle test completed (synthetic data only)")


if __name__ == "__main__":
    main()
