#!/usr/bin/env python3
"""Verify a pre-authorized Gmail test tenant with a GET-only Superglue tool.

This smoke test never prints Gmail message content or credentials. It seeds the
tenant service-account key into an ephemeral SQLite database using the same
Fernet encryption path as PARWA, verifies OAuth status, then executes the
configured read-only tool through PARWA's durable Superglue client.
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def validate_gmail_read_tool(tool: dict) -> None:
    """Fail closed unless the tool is exactly one OAuth-backed Gmail profile GET."""
    if not isinstance(tool, dict) or tool.get("archived") is True:
        raise ValueError("The configured Gmail read tool is missing or archived")

    steps = tool.get("steps")
    if not isinstance(steps, list) or len(steps) != 1:
        raise ValueError("The Gmail smoke tool must contain exactly one request step")

    step = steps[0]
    config = step.get("config") if isinstance(step, dict) else None
    if not isinstance(config, dict) or str(config.get("type") or "").lower() != "request":
        raise ValueError("The Gmail smoke tool must contain exactly one request step")

    if str(config.get("method") or "").upper() != "GET":
        raise ValueError("The Gmail smoke tool must be read-only (GET requests only)")
    if str(config.get("systemId") or "").lower() != "gmail":
        raise ValueError("The Gmail request must use the tenant's Gmail system")

    target = urlparse(str(config.get("url") or ""))
    try:
        port = target.port
    except ValueError as exc:
        raise ValueError("The Gmail profile URL contains an invalid port") from exc
    if (
        target.scheme != "https"
        or target.hostname != "gmail.googleapis.com"
        or target.path != "/gmail/v1/users/me/profile"
        or target.query
        or target.fragment
        or target.username
        or target.password
        or port not in (None, 443)
    ):
        raise ValueError(
            "The Gmail smoke tool must call only "
            "GET https://gmail.googleapis.com/gmail/v1/users/me/profile"
        )

    headers = config.get("headers") or {}
    if not isinstance(headers, dict):
        raise ValueError("The Gmail smoke tool request headers are invalid")
    if any(str(name).lower() == "authorization" for name in headers):
        raise ValueError(
            "The Gmail smoke tool must use the tenant's Superglue OAuth credentials, "
            "not a manually supplied Authorization header"
        )

    schema = tool.get("inputSchema") or {}
    if isinstance(schema, str):
        import json
        try:
            schema = json.loads(schema)
        except (TypeError, ValueError) as exc:
            raise ValueError("The Gmail tool input schema is invalid") from exc
    required = schema.get("required", []) if isinstance(schema, dict) else []
    if required:
        raise ValueError(
            "The Gmail smoke tool must be configured without required input fields"
        )

def _bootstrap_test_tenant(tenant_id: str, tenant_api_key: str) -> None:
    """Create the ephemeral tenant row and persist its service key encrypted."""
    from database.base import SessionLocal, init_db
    import database.models  # noqa: F401 - register all mapped tables
    from database.models.core import Company
    from database.models.integration import SuperglueTenantAccount
    from shared.utils.token_encryption import encrypt_token, decrypt_token

    init_db()
    db = SessionLocal()
    try:
        company = db.query(Company).filter(Company.id == tenant_id).first()
        if not company:
            company = Company(
                id=tenant_id,
                name="PARWA Gmail Provider Smoke Test",
                industry="technology",
                subscription_tier="parwa",
                subscription_status="active",
                mode="shadow",
            )
            db.add(company)
            db.flush()

        account = db.query(SuperglueTenantAccount).filter(
            SuperglueTenantAccount.company_id == tenant_id
        ).first()
        encrypted_key = encrypt_token(tenant_api_key)
        if account:
            account.service_account_id = f"github-gmail-smoke-{tenant_id}"
            account.api_key_encrypted = encrypted_key
            account.status = "active"
            account.error_message = None
        else:
            db.add(SuperglueTenantAccount(
                company_id=tenant_id,
                service_account_id=f"github-gmail-smoke-{tenant_id}",
                api_key_encrypted=encrypted_key,
                status="active",
            ))
        db.commit()

        stored = db.query(SuperglueTenantAccount).filter(
            SuperglueTenantAccount.company_id == tenant_id,
            SuperglueTenantAccount.status == "active",
        ).first()
        if not stored or decrypt_token(stored.api_key_encrypted) != tenant_api_key:
            raise RuntimeError("Tenant service-account key could not be safely loaded from the test database")
    finally:
        db.close()


async def run_smoke() -> None:
    required_env = (
        "SUPERGLUE_API_URL",
        "SUPERGLUE_AUTH_TOKEN",
        "SUPERGLUE_TEST_TENANT_ID",
        "SUPERGLUE_TEST_TENANT_API_KEY",
        "SUPERGLUE_GMAIL_READ_TOOL_ID",
    )
    missing = [name for name in required_env if not os.environ.get(name, "").strip()]
    if missing:
        raise RuntimeError("Missing required GitHub Actions secrets: " + ", ".join(missing))

    tenant_id = os.environ["SUPERGLUE_TEST_TENANT_ID"].strip()
    tenant_api_key = os.environ["SUPERGLUE_TEST_TENANT_API_KEY"].strip()
    raw_tool_id = os.environ["SUPERGLUE_GMAIL_READ_TOOL_ID"].strip()

    _bootstrap_test_tenant(tenant_id, tenant_api_key)

    from app.core import superglue_client

    if not superglue_client.is_configured():
        raise RuntimeError("Superglue API URL or administrative token is unavailable")

    actual_tool_id = superglue_client.namespaced_tool_id(raw_tool_id, tenant_id)
    if not await superglue_client.verify_tool_exists(raw_tool_id, tenant_id=tenant_id):
        raise RuntimeError("The configured Gmail read tool is not available to this tenant")

    url, _ = superglue_client._get_config()
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(
            f"{url}/v1/tools/{quote(actual_tool_id, safe='')}",
            headers={
                "Authorization": f"Bearer {tenant_api_key}",
                **superglue_client._session_headers(),
            },
        )
    if response.status_code != 200:
        raise RuntimeError(f"Could not inspect the tenant Gmail tool (HTTP {response.status_code})")

    tool_payload = response.json()
    tool_definition = tool_payload.get("data", tool_payload) if isinstance(tool_payload, dict) else {}
    validate_gmail_read_tool(tool_definition)

    oauth_status = await superglue_client.check_oauth_credentials("gmail", tenant_id)
    if oauth_status.get("success") is not True or oauth_status.get("connected") is not True:
        raise RuntimeError("The dedicated test tenant does not have an authorized Gmail OAuth connection")

    result = await superglue_client.execute_tool(
        raw_tool_id,
        {},
        tenant_id=tenant_id,
        idempotency_key=f"{tenant_id}:gmail-read-smoke:{uuid.uuid4()}",
        safety_level="read",
    )
    if result.get("success") is not True:
        raise RuntimeError("The read-only Gmail tool execution did not succeed: " + str(result.get("error") or "unknown error")[:240])

    step_results = result.get("step_results") or []
    if any(isinstance(step, dict) and step.get("success") is False for step in step_results):
        raise RuntimeError("The Gmail tool reported an unsuccessful execution step")

    from database.base import SessionLocal
    from database.models.core import SuperglueCallQueue

    db = SessionLocal()
    try:
        unresolved = db.query(SuperglueCallQueue).filter(
            SuperglueCallQueue.company_id == tenant_id,
            SuperglueCallQueue.tool_id == actual_tool_id,
            SuperglueCallQueue.status.in_(["in_progress", "recovering"]),
        ).count()
    finally:
        db.close()

    if unresolved:
        raise RuntimeError("The successful Gmail read left an unresolved durable execution queue record")

    print("PASS: Gmail OAuth is authorized and the tenant's GET-only Gmail tool executed through PARWA.")
    print("PASS: PARWA's durable Superglue call queue contains no unresolved execution for this tool.")
    print("No Gmail message content or credential values were printed.")


def main() -> int:
    try:
        asyncio.run(run_smoke())
        return 0
    except Exception as exc:
        # Exceptions are sanitized by the clients; never print environment values.
        print(f"FAIL: Gmail read-only provider smoke check: {str(exc)[:400]}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
