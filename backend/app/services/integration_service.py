"""
PARWA Integration Service

Business logic for third-party integration management.

Uses real database persistence via SQLAlchemy (Integration model).
Uses the unified integration catalog (app.core.integration_catalog)
for validation and test connections per D6 (pre-written HTTP calls, NO AI).

BC-001: All operations scoped to company_id.
"""

import json
import base64
import logging
import re
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

import httpx
from sqlalchemy.orm import Session

from shared.utils.token_encryption import encrypt_token
from sqlalchemy import and_

from app.exceptions import ValidationError
from app.logger import get_logger
from app.core.integration_catalog import (
    get_integration_by_key,
    get_catalog,
    get_catalog_for_industry,
    CATALOG,
)
from database.models.integration import Integration

logger = get_logger("integration_service")

# Status values for integrations
STATUS_PENDING = "pending"
STATUS_ACTIVE = "active"
STATUS_ERROR = "error"
STATUS_DISCONNECTED = "disconnected"
STATUS_DISCONNECT_PENDING = "disconnect_pending"
STATUS_REVOCATION_FAILED = "revocation_failed"
STATUS_CONNECTED = "connected"
STATUS_VERIFIED = "verified"
CONNECTED_STATUSES = (STATUS_ACTIVE, STATUS_VERIFIED)


def _catalog_uses_oauth2(catalog_entry: Any) -> bool:
    """Return whether a catalog entry requires OAuth2 without assuming test/schema shape."""
    auth_schema = getattr(catalog_entry, "auth_schema", None)
    auth_type = getattr(auth_schema, "auth_type", None)
    return getattr(auth_type, "value", auth_type) == "oauth2"


class IntegrationService:
    """Service for managing third-party integrations backed by real DB."""

    def __init__(self, db: Session):
        self.db = db

    # ── CRUD Operations ──────────────────────────────────────────

    def create_integration(
        self,
        company_id: str,
        integration_type: str,
        name: str,
        config: Dict[str, Any],
        validate: bool = True,
    ) -> Dict[str, Any]:
        """Create a new integration with optional credential validation.

        Uses the unified catalog for field validation and test connections.
        """
        # Validate integration type against catalog
        catalog_entry = get_integration_by_key(integration_type)
        if not catalog_entry:
            valid_keys = [i.key for i in CATALOG]
            raise ValidationError(
                message=f"Invalid integration type: {integration_type}",
                details={"valid_types": valid_keys},
            )

        if _catalog_uses_oauth2(catalog_entry):
            raise ValidationError(
                message=(
                    "This provider requires an OAuth2 authorization and token-refresh flow that is not "
                    "available in this deployment. Connect it with a provider API token through a supported "
                    "connector instead."
                ),
                details={"integration_type": integration_type, "auth_type": "oauth2"},
            )

        # Validate required fields from catalog auth schema
        required_fields = [f.name for f in catalog_entry.auth_schema.fields if f.required]
        missing_fields = [f for f in required_fields if not config.get(f)]
        if missing_fields:
            raise ValidationError(
                message=f"Missing required fields: {', '.join(missing_fields)}",
                details={"missing_fields": missing_fields},
            )

        # Initial status
        status = STATUS_PENDING
        test_result = None

        # Validate credentials before saving
        if validate:
            test_result = self._test_credentials(integration_type, config)
            status = STATUS_ACTIVE if test_result.get("success") else STATUS_ERROR
        else:
            # Skipping validation must never make credentials executable.
            # Keep the integration pending until an explicit provider test succeeds.
            status = STATUS_PENDING

        created_at = datetime.now(timezone.utc)
        integration = Integration(
            company_id=company_id,
            integration_type=integration_type,
            name=name,
            status=status,
            credentials_encrypted=encrypt_token(json.dumps(config)),
            settings="{}",
            error_message=test_result.get("message") if test_result and not test_result.get("success") else None,
            created_at=created_at,
            updated_at=created_at,
        )
        if test_result is not None:
            # Preserve evidence from the initial credential check. A legacy
            # active row without this health-check record remains unverified.
            self.record_test_result(
                integration,
                bool(test_result.get("success")),
                str(test_result.get("message") or "Credential check completed"),
                created_at,
            )

        # Schema lifecycle is owned by Alembic; never perform DDL or commit
        # unrelated caller work from a service method.
        self.db.add(integration)
        self.db.flush()

        logger.info("integration_created id=%s company=%s type=%s status=%s",
                     integration.id, company_id, integration_type, status)

        return self._to_dict(integration, mask_credentials=True)

    def get_integrations(
        self,
        company_id: str,
        status: Optional[str] = None,
        integration_type: Optional[str] = None,
        active_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """List integrations for a company with optional filters."""
        query = self.db.query(Integration).filter(
            Integration.company_id == company_id
        )

        if status:
            query = query.filter(Integration.status == status)

        if integration_type:
            query = query.filter(Integration.integration_type == integration_type.lower())

        if active_only:
            query = query.filter(Integration.status.in_(CONNECTED_STATUSES))

        integrations = query.order_by(Integration.created_at.desc()).all()

        return [self._to_dict(i, mask_credentials=True) for i in integrations]

    def get_integration(self, integration_id: str, company_id: str) -> Optional[Dict[str, Any]]:
        """Get a single integration by ID, scoped to company."""
        integration = self.db.query(Integration).filter(
            and_(
                Integration.id == integration_id,
                Integration.company_id == company_id,
            )
        ).first()

        if not integration:
            return None

        return self._to_dict(integration, mask_credentials=True)

    def begin_disconnect(self, integration_id: str, company_id: str) -> Optional[Dict[str, Any]]:
        """Disable credential use before attempting local cleanup or provider revocation."""
        integration = self._get_integration_row(integration_id, company_id)
        if not integration:
            return None

        if integration.status == STATUS_DISCONNECTED:
            return {
                "id": integration.id,
                "type": integration.integration_type,
                "name": integration.name,
                "status": STATUS_DISCONNECTED,
                "already_disconnected": True,
                "is_superglue_managed": False,
            }

        settings = self._parse_json(integration.settings) or {}
        integration.status = STATUS_DISCONNECT_PENDING
        integration.error_message = None
        integration.updated_at = datetime.now(timezone.utc)
        self.db.flush()

        return {
            "id": integration.id,
            "type": integration.integration_type,
            "name": integration.name,
            "status": STATUS_DISCONNECT_PENDING,
            "already_disconnected": False,
            # Superglue-created rows persist auth_type in their settings metadata.
            # Direct catalogue connections do not, and have no generic revoke API.
            "is_superglue_managed": bool(settings.get("auth_type")),
        }

    @staticmethod
    def set_database_connection_status(
        db: Session,
        company_id: str,
        integration_name: str,
        status: str,
    ) -> bool:
        """Keep a tenant's discovered database out of agent context while disconnecting."""
        from database.models.integration import DBConnection

        connection = db.query(DBConnection).filter(
            DBConnection.company_id == str(company_id),
            DBConnection.name == integration_name,
        ).first()
        if not connection:
            return False

        connection.status = status
        connection.updated_at = datetime.now(timezone.utc)
        return True

    def mark_disconnect_failed(
        self, integration_id: str, company_id: str, error_message: str,
    ) -> bool:
        """Keep a failed disconnect disabled and available for a safe retry."""
        integration = self._get_integration_row(integration_id, company_id)
        if not integration:
            return False
        if integration.status not in (STATUS_DISCONNECT_PENDING, STATUS_REVOCATION_FAILED):
            raise ValidationError(message="Integration is not in a disconnecting state.")

        integration.status = STATUS_REVOCATION_FAILED
        integration.error_message = str(error_message)[:500]
        integration.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return True

    def mark_disconnected(self, integration_id: str, company_id: str) -> bool:
        """Complete a disconnect only after remote revocation and local cleanup succeed."""
        integration = self._get_integration_row(integration_id, company_id)
        if not integration:
            return False
        if integration.status != STATUS_DISCONNECT_PENDING:
            raise ValidationError(message="Integration must be disconnect_pending before completion.")

        integration.status = STATUS_DISCONNECTED
        integration.credentials_encrypted = None
        integration.error_message = None
        integration.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return True

    def test_integration(
        self,
        integration_id: str,
        company_id: str,
    ) -> Dict[str, Any]:
        """Test an existing integration's connectivity."""
        integration = self.db.query(Integration).filter(
            and_(
                Integration.id == integration_id,
                Integration.company_id == company_id,
            )
        ).first()

        if not integration:
            raise ValidationError(
                message="Integration not found.",
                details={"integration_id": integration_id},
            )

        if integration.status in (STATUS_DISCONNECT_PENDING, STATUS_REVOCATION_FAILED, STATUS_DISCONNECTED):
            raise ValidationError(
                message=(
                    "This integration is disconnecting or disconnected. "
                    "Reconnect it with fresh credentials first."
                )
            )

        config = self._load_credentials(integration) or {}
        result = self._test_credentials(integration.integration_type, config)

        # Record only the explicit probe as test evidence; ordinary updates are not tests.
        tested_at = datetime.now(timezone.utc)
        success = bool(result.get("success"))
        message = result.get("message", "Test not performed")
        new_status = STATUS_ACTIVE if success else STATUS_ERROR
        integration.status = new_status
        integration.error_message = None if success else message
        self.record_test_result(integration, success, message, tested_at)
        integration.updated_at = tested_at
        self.db.flush()

        logger.info("integration_tested id=%s company=%s success=%s",
                     integration_id, company_id, success)

        return {
            "integration_id": integration_id,
            "success": success,
            "message": message,
            "status": new_status,
            "tested_at": tested_at.isoformat(),
        }

    def update_integration(
        self,
        integration_id: str,
        company_id: str,
        updates: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Update integration fields."""
        integration = self.db.query(Integration).filter(
            and_(
                Integration.id == integration_id,
                Integration.company_id == company_id,
            )
        ).first()

        if not integration:
            raise ValidationError(
                message="Integration not found.",
                details={"integration_id": integration_id},
            )

        if integration.status in (STATUS_DISCONNECT_PENDING, STATUS_REVOCATION_FAILED, STATUS_DISCONNECTED):
            if "status" in updates or "credentials_encrypted" in updates:
                raise ValidationError(
                    message="Reconnect with fresh credentials instead of changing a disconnecting integration."
                )

        if "credentials_encrypted" in updates:
            catalog_entry = get_integration_by_key(integration.integration_type)
            if catalog_entry and _catalog_uses_oauth2(catalog_entry):
                raise ValidationError(
                    message="OAuth2 credentials cannot be stored as a static token. Complete a supported OAuth flow instead."
                )
            updates = dict(updates)
            updates.setdefault("status", STATUS_PENDING)
            updates.setdefault("error_message", None)
            settings = self._parse_json(integration.settings) or {}
            settings.pop("auth_type", None)
            integration.settings = json.dumps(settings)

        allowed_fields = {"name", "status", "credentials_encrypted", "settings", "error_message"}
        for field, value in updates.items():
            if field in allowed_fields:
                if field == "credentials_encrypted":
                    if isinstance(value, str):
                        try:
                            value = json.loads(value)
                        except (TypeError, ValueError):
                            raise ValidationError(message="Credentials must be supplied as a JSON object.")
                    if not isinstance(value, dict):
                        raise ValidationError(message="Credentials must be supplied as a JSON object.")
                    value = encrypt_token(json.dumps(value))
                if field == "settings" and isinstance(value, dict):
                    value = json.dumps(value)
                setattr(integration, field, value)

        integration.updated_at = datetime.now(timezone.utc)
        self.db.flush()

        return self._to_dict(integration, mask_credentials=True)

    def delete_integration(
        self,
        integration_id: str,
        company_id: str,
    ) -> bool:
        """Delete an integration."""
        integration = self.db.query(Integration).filter(
            and_(
                Integration.id == integration_id,
                Integration.company_id == company_id,
            )
        ).first()

        if not integration:
            raise ValidationError(
                message="Integration not found.",
                details={"integration_id": integration_id},
            )
        if integration.status != STATUS_DISCONNECTED or integration.credentials_encrypted:
            raise ValidationError(
                message="Integration must be fully disconnected and credentials cleared before deletion."
            )

        self.db.delete(integration)
        self.db.flush()

        logger.info("integration_deleted id=%s company=%s", integration_id, company_id)

        return True

    def _get_integration_row(self, integration_id: str, company_id: str) -> Optional[Integration]:
        """Load a single integration while enforcing tenant ownership."""
        return self.db.query(Integration).filter(
            and_(
                Integration.id == integration_id,
                Integration.company_id == company_id,
            )
        ).first()

    def get_active_integrations(self, company_id: str) -> List[Dict[str, Any]]:
        """Get all connected, verified, or active integrations for a company."""
        return self.get_integrations(company_id, active_only=True)

    def get_integrations_by_type(self, company_id: str, integration_type: str) -> List[Dict[str, Any]]:
        """Get integrations filtered by type."""
        return self.get_integrations(company_id, integration_type=integration_type)

    # ── Credential Lookup for Internal Pipeline Use (BC-MCP-Wiring) ─

    def get_credential_config(
        self,
        company_id: str,
        integration_type: str,
    ) -> Optional[Dict[str, Any]]:
        """Load DECRYPTED credentials for a single active integration.

        This is the internal-use counterpart to `_to_dict(mask_credentials=True)`.
        The pipeline nodes (node_6_5_deliver, node_8_super_node) need the REAL
        api_key / access_token to pass into CRMBridge / provider adapters —
        the masked form returned by get_integration() is useless for actually
        calling the provider API.

        Lookup rules:
          - Scope by company_id + integration_type + connected status
          - Require PARWA verification evidence; "active" alone is not proof
          - If multiple rows exist, return the most recently updated
          - Returns None if no verified integration is found
          - NEVER expose this via a public API endpoint — internal callers only

        Args:
            company_id: Tenant scope
            integration_type: Catalog key, e.g. "hubspot", "zendesk", "shopify"

        Returns:
            Dict of real credential fields (e.g. {"access_token": "pat-..."}),
            or None if no active integration is connected.
        """
        integration = (
            self.db.query(Integration)
            .filter(
                and_(
                    Integration.company_id == company_id,
                    Integration.integration_type == integration_type,
                    Integration.status.in_(CONNECTED_STATUSES),
                )
            )
            .order_by(Integration.updated_at.desc())
            .first()
        )
        if not integration:
            return None

        # Status alone is not evidence: active rows need a successful recorded
        # health check, while verified rows are accepted by the shared policy.
        from app.services.integration_requirements import is_integration_verified

        if not is_integration_verified(integration):
            return None

        # OAuth tokens live only in the tenant's Superglue service-account
        # connection. Never pretend local metadata fields are provider auth.
        settings = integration.settings or {}
        if isinstance(settings, str):
            try:
                settings = json.loads(settings)
            except (TypeError, ValueError):
                settings = {}
        if isinstance(settings, dict) and settings.get("auth_type") == "oauth":
            return None

        credentials = self._load_credentials(integration)
        return credentials if isinstance(credentials, dict) and credentials else None

    def get_crm_config_for_tenant(
        self,
        company_id: str,
        crm_provider: str,
    ) -> Optional[Dict[str, Any]]:
        """Convenience wrapper: load CRM credentials by provider name.

        Maps the `crm_provider` string carried in pipeline state
        (e.g. "hubspot", "zendesk") to the matching integration_type
        in the catalog and returns the decrypted config.

        Args:
            company_id: Tenant scope
            crm_provider: Lowercase provider name from state.metadata.crm_provider

        Returns:
            Decrypted config dict, or None if no active integration found.
        """
        if not company_id or not crm_provider:
            return None
        provider_key = crm_provider.lower().strip()
        # Catalog keys are lowercase provider names already (hubspot, zendesk, etc.)
        return self.get_credential_config(company_id, provider_key)

    # ── Connection Test Methods (D6 — Generic, Catalog-Driven) ────

    def _test_credentials(
        self,
        integration_type: str,
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Test integration credentials using the catalog's pre-written test call.

        Per D6: Pre-written HTTP test calls — NO AI tokens spent.
        1-2 second response. Clear error messages.
        """
        # ── SMTP: special-case — test via real SMTP login, not HTTP ──
        if integration_type == "smtp":
            try:
                from app.security.outbound_url import verify_public_smtp_login

                verify_public_smtp_login(
                    host=str(config.get("smtp_host") or ""),
                    port=int(config.get("smtp_port") or 587),
                    username=str(config.get("username") or ""),
                    password=str(config.get("password") or ""),
                    use_tls=str(config.get("use_tls", "true")).lower() in ("true", "1", "yes"),
                    timeout=10.0,
                )
                return {
                    "success": True,
                    "message": "SMTP login verified over TLS; no email was sent.",
                }
            except Exception as exc:
                logger.warning("smtp_connection_check_failed error_type=%s", type(exc).__name__)
                return {
                    "success": False,
                    "message": f"SMTP connection or authentication failed ({type(exc).__name__}).",
                }

        catalog_entry = get_integration_by_key(integration_type)
        if not catalog_entry:
            return {"success": False, "message": f"Unknown integration type: {integration_type}"}

        if _catalog_uses_oauth2(catalog_entry):
            return {
                "success": False,
                "message": "OAuth2 authorization is not implemented for this provider in the current deployment.",
            }

        tc = catalog_entry.test_connection

        # Build URL by replacing {field_name} with config values
        url = tc.url_template
        for key, value in config.items():
            url = url.replace(f"{{{key}}}", str(value))

        # Build headers by replacing {field_name} with config values
        headers: Dict[str, str] = {}
        for hk, hv in tc.headers_template.items():
            for key, value in config.items():
                hv = hv.replace(f"{{{key}}}", str(value))
            headers[hk] = hv

        # Add auth headers based on auth type
        auth_schema = catalog_entry.auth_schema
        if auth_schema.auth_type.value == "basic_auth":
            # Build basic auth from the first text + first password fields
            text_fields = [f for f in auth_schema.fields if f.type == "text" and f.name not in ("subdomain", "domain", "store_url", "store_hash", "company_domain", "base_url")]
            pass_fields = [f for f in auth_schema.fields if f.type == "password"]
            if text_fields and pass_fields:
                username = config.get(text_fields[0].name, "")
                password = config.get(pass_fields[0].name, "")
                if username or password:
                    encoded = base64.b64encode(f"{username}:{password}".encode()).decode()
                    headers["Authorization"] = f"Basic {encoded}"

        try:
            from app.security.outbound_url import request_public_https_url

            status_code, _response_headers, response_body = request_public_https_url(
                tc.method,
                url,
                headers=headers,
                timeout=10.0,
            )

            # Check success based on catalog config
            if tc.success_check == "json_ok_true":
                try:
                    data = json.loads(response_body)
                    if data.get("ok"):
                        return {"success": True, "message": tc.success_message}
                    else:
                        return {"success": False, "message": f"API returned error: {data.get('error', 'Unknown')}"}
                except Exception:
                    return {"success": False, "message": f"Invalid JSON response (status {status_code})"}
            elif tc.success_check == "status_200_or_201":
                if status_code in (200, 201):
                    return {"success": True, "message": tc.success_message}
                else:
                    return {"success": False, "message": f"API returned {status_code}: {response_body[:200]}"}
            else:  # status_200
                if status_code == 200:
                    return {"success": True, "message": tc.success_message}
                else:
                    return {"success": False, "message": f"API returned {status_code}: {response_body[:200]}"}

        except httpx.TimeoutException:
            return {"success": False, "message": f"Connection to {catalog_entry.name} timed out"}
        except Exception as e:
            return {"success": False, "message": f"{catalog_entry.name} connection failed: {str(e)}"}

    # ── Helpers ───────────────────────────────────────────────────

    def _load_credentials(self, integration: Integration) -> Optional[Dict[str, Any]]:
        """Read encrypted credentials and migrate legacy plaintext JSON on access."""
        raw_value = integration.credentials_encrypted
        config = self._parse_json(raw_value)
        if config is None:
            return None

        # Older rows stored JSON directly despite the credentials_encrypted
        # column name. Re-encrypt them on first successful read so the
        # compatibility path is temporary and self-healing.
        try:
            legacy_value = json.loads(raw_value) if isinstance(raw_value, str) else None
        except (json.JSONDecodeError, TypeError):
            legacy_value = None
        if isinstance(legacy_value, dict):
            integration.credentials_encrypted = encrypt_token(json.dumps(legacy_value))
            self.db.flush()
        return config

    def _to_dict(self, integration: Integration, mask_credentials: bool = False) -> Dict[str, Any]:
        """Convert Integration ORM object to dict."""
        config = self._load_credentials(integration) or {}
        settings = self._parse_json(integration.settings) or {}
        health_check = settings.get("health_check") or {}

        if mask_credentials and config:
            config = _mask_config(config)

        return {
            "id": integration.id,
            "company_id": integration.company_id,
            "type": integration.integration_type,
            "name": integration.name,
            "status": integration.status,
            "config": config,
            "settings": settings,
            "last_test_at": health_check.get("tested_at"),
            "last_test_result": health_check.get("message"),
            "last_test_success": health_check.get("success"),
            "last_sync": integration.last_sync.isoformat() if integration.last_sync else None,
            "error_message": integration.error_message,
            "created_at": integration.created_at.isoformat() if integration.created_at else None,
            "updated_at": integration.updated_at.isoformat() if integration.updated_at else None,
        }

    @staticmethod
    def _parse_json(text_field: Any) -> Optional[Dict[str, Any]]:
        """Parse legacy JSON, dict settings, or Fernet-encrypted integration credentials."""
        if isinstance(text_field, dict):
            return text_field
        if not text_field:
            return None
        try:
            value = json.loads(text_field)
            return value if isinstance(value, dict) else None
        except (json.JSONDecodeError, TypeError):
            pass
        try:
            from shared.utils.token_encryption import decrypt_token
            decrypted = decrypt_token(text_field)
            value = json.loads(decrypted) if decrypted else None
            return value if isinstance(value, dict) else None
        except Exception:
            logger.warning("integration_credentials_decrypt_failed")
            return None

    @staticmethod
    def record_test_result(
        integration: Integration,
        success: bool,
        message: str,
        tested_at: Optional[datetime | str] = None,
    ) -> None:
        """Persist the timestamp and outcome of an actual authenticated health check."""
        timestamp = tested_at.isoformat() if isinstance(tested_at, datetime) else tested_at
        settings = IntegrationService._parse_json(integration.settings) or {}
        settings["health_check"] = {
            "tested_at": timestamp or datetime.now(timezone.utc).isoformat(),
            "success": bool(success),
            "message": str(message or "")[:500],
        }
        integration.settings = json.dumps(settings)


# ── Module-level Helper Functions ───────────────────────────────────


def _mask_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Mask secret-like integration fields recursively before API responses."""
    sensitive_keys = (
        "api_key", "apikey", "api_token", "token", "access_key",
        "secret", "password", "refresh_token", "bot_token", "client_secret",
        "consumer_secret", "consumer_key", "private_key", "privatekey",
        "private_api_key", "api_secret", "authorization", "credential",
        "signature", "jwt",
    )

    def mask_value(key: str, value: Any) -> Any:
        normalized_key = key.lower().replace("-", "_")
        if any(part in normalized_key for part in sensitive_keys):
            if isinstance(value, str) and len(value) > 4:
                return value[:4] + "****"
            return "****"
        if isinstance(value, dict):
            return {nested_key: mask_value(nested_key, nested_value) for nested_key, nested_value in value.items()}
        if isinstance(value, list):
            return [mask_value("", item) for item in value]
        return value

    return {key: mask_value(key, value) for key, value in config.items()}
