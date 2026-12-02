"""
PARWA Superglue Systems Router — Onboarding integration connections.

Replaces the removed Nango OAuth layer. Lets users connect their external
apps (Shopify, Gmail, Slack, HubSpot, etc.) via Superglue during onboarding
Step 2 and from the /dashboard/integrations page.

For CRM systems, also registers an MCPConnection record so PARWA's 8-node
pipeline can access the CRM on every ticket.

Endpoints:
- GET    /api/superglue/systems/catalog   — Curated list of popular systems to connect
- GET    /api/superglue/systems           — List tenant's connected systems
- POST   /api/superglue/systems           — Connect a new system (+ MCPConnection if CRM)
- GET    /api/superglue/systems/{id}      — Get one connected system
- POST   /api/superglue/systems/{id}/verify — Verify connection + MCP registration
- DELETE /api/superglue/systems/{id}      — Disconnect a system (+ remove MCPConnection)

BC-001: All operations scoped to authenticated user's company_id (tenant isolation).
        System IDs are namespaced as tenant_{company_id}__{system_id} in Superglue.
"""

import asyncio
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core import superglue_client
from app.core.custom_provider_healthcheck import verify_custom_provider_credentials
from app.logger import get_logger
from database.base import get_db
from database.models.core import User
from database.models.integration import MCPConnection, Integration, DBConnection
from shared.utils.token_encryption import encrypt_token, decrypt_token


router = APIRouter(prefix="/api/superglue", tags=["superglue-systems"])

logger = get_logger("superglue_systems_api")


# ── Curated catalog (replaces Nango's 6-provider list) ────────────────
# These are popular systems PARWA customers commonly connect. Users can
# also connect ANY custom system via the POST endpoint with a custom URL.
#
# Auth types:
#   "oauth"    → Use the Superglue-managed browser consent flow; tokens stay in Superglue.
#   "api_key"  → Show URL + API Key form (+ optional extra_fields per system)
#   "database" → Show host/port/db/user/pass form (+ optional extra_fields for Snowflake/BigQuery)
#   "smtp"     → Show SMTP form (host + port + user + pass for custom email)
#
# auth_schema: list of extra fields to show BEFORE the standard API Key field.
#   Each field: {"key": "field_name", "label": "Label", "type": "text|email|password", "required": bool, "placeholder": "..."}

POPULAR_SYSTEMS: List[Dict[str, Any]] = [
    # ── CRM (OAuth + API key mix) ──
    {"id": "hubspot",      "name": "HubSpot",           "icon": "🎯", "url_hint": "https://api.hubapi.com",         "category": "CRM",           "auth_type": "oauth"},
    {"id": "salesforce",   "name": "Salesforce",        "icon": "☁️", "url_hint": "https://login.salesforce.com",   "category": "CRM",           "auth_type": "oauth"},
    {"id": "zendesk",      "name": "Zendesk",           "icon": "🎫", "url_hint": "https://{subdomain}.zendesk.com/api/v2", "category": "Helpdesk", "auth_type": "api_key",
     "auth_schema": [
         {"key": "subdomain", "label": "Subdomain", "type": "text", "required": True, "placeholder": "mycompany"},
         {"key": "email", "label": "Email", "type": "email", "required": True, "placeholder": "admin@company.com"},
     ]},
    {"id": "freshdesk",    "name": "Freshdesk",         "icon": "🎫", "url_hint": "https://{domain}.freshdesk.com/api/v2", "category": "Helpdesk", "auth_type": "api_key",
     "auth_schema": [
         {"key": "domain", "label": "Domain", "type": "text", "required": True, "placeholder": "mycompany.freshdesk.com"},
     ]},
    {"id": "zoho",         "name": "Zoho CRM",          "icon": "🏢", "url_hint": "https://www.zohoapis.com/crm/v2", "category": "CRM",        "auth_type": "oauth"},
    {"id": "pipedrive",    "name": "Pipedrive",         "icon": "🔄", "url_hint": "https://api.pipedrive.com",      "category": "CRM",           "auth_type": "api_key"},

    # ── E-commerce ──
    {"id": "shopify",      "name": "Shopify",           "icon": "🛒", "url_hint": "https://{store}.myshopify.com", "category": "E-commerce",    "auth_type": "oauth",
     "auth_schema": [
         {"key": "store", "label": "Store subdomain", "type": "text", "required": True, "placeholder": "mystore"},
     ]},

    # ── Email (OAuth + API key + SMTP mix) ──
    {"id": "gmail",        "name": "Gmail",             "icon": "📧", "url_hint": "https://gmail.googleapis.com",   "category": "Email",         "auth_type": "oauth"},
    {"id": "brevo",        "name": "Brevo",             "icon": "📧", "url_hint": "https://api.brevo.com",          "category": "Email",         "auth_type": "api_key"},
    {"id": "sendgrid",     "name": "SendGrid",          "icon": "📧", "url_hint": "https://api.sendgrid.com",       "category": "Email",         "auth_type": "api_key"},
    {"id": "custom-smtp",  "name": "Custom SMTP",       "icon": "✉️", "url_hint": "smtp://{smtp_host}:{smtp_port}", "category": "Email", "auth_type": "smtp",
     "auth_schema": [
         {"key": "smtp_host", "label": "SMTP Host", "type": "text", "required": True, "placeholder": "smtp.gmail.com"},
         {"key": "smtp_port", "label": "SMTP Port", "type": "text", "required": True, "placeholder": "587"},
         {"key": "username", "label": "SMTP Username", "type": "text", "required": True, "placeholder": "you@example.com"},
         {"key": "password", "label": "SMTP App Password", "type": "password", "required": True},
         {"key": "from_email", "label": "Sender Email", "type": "email", "required": True, "placeholder": "sender@example.com"},
         {"key": "use_tls", "label": "Use TLS", "type": "text", "required": False, "placeholder": "true"},
     ]},

    # ── Payments ──
    {"id": "stripe",       "name": "Stripe",            "icon": "💳", "url_hint": "https://api.stripe.com",         "category": "Payments",      "auth_type": "api_key"},
    {"id": "razorpay",     "name": "Razorpay",          "icon": "💰", "url_hint": "https://api.razorpay.com",       "category": "Payments",      "auth_type": "api_key",
     "auth_schema": [
         {"key": "key_id", "label": "Key ID", "type": "text", "required": True, "placeholder": "rzp_live_xxx"},
     ]},
    {"id": "paypal",       "name": "PayPal",            "icon": "💳", "url_hint": "https://api.paypal.com",         "category": "Payments",      "auth_type": "oauth"},

    # ── Communication ──
    {"id": "slack",        "name": "Slack",             "icon": "💬", "url_hint": "https://slack.com/api",          "category": "Communication", "auth_type": "oauth"},
    {"id": "twilio",       "name": "Twilio",            "icon": "📱", "url_hint": "https://api.twilio.com",         "category": "Communication", "auth_type": "api_key",
     "auth_schema": [
         {"key": "account_sid", "label": "Account SID", "type": "text", "required": True, "placeholder": "ACxxx"},
     ]},

    # ── Dev Tools / Productivity ──
    {"id": "github",       "name": "GitHub",            "icon": "🐙", "url_hint": "https://api.github.com",         "category": "Dev Tools",     "auth_type": "oauth"},
    {"id": "notion",       "name": "Notion",            "icon": "📝", "url_hint": "https://api.notion.com/v1",      "category": "Productivity",  "auth_type": "oauth"},
    {"id": "jira",         "name": "Jira",              "icon": "🟦", "url_hint": "https://{subdomain}.atlassian.net", "category": "Project Management", "auth_type": "oauth",
     "auth_schema": [
         {"key": "subdomain", "label": "Atlassian site", "type": "text", "required": True, "placeholder": "mycompany"},
     ]},
    {"id": "google-analytics", "name": "Google Analytics", "icon": "📊", "url_hint": "https://analyticsreporting.googleapis.com", "category": "Analytics", "auth_type": "oauth"},

    # ── Databases (standard host/port form) ──
    {"id": "postgres",     "name": "PostgreSQL",        "icon": "🗄️", "url_hint": "", "category": "Database",       "auth_type": "database", "db_type": "postgresql"},
    {"id": "mysql",        "name": "MySQL",             "icon": "🗄️", "url_hint": "", "category": "Database",       "auth_type": "database", "db_type": "mysql"},
    {"id": "mongodb",      "name": "MongoDB",           "icon": "🍃", "url_hint": "", "category": "Database",       "auth_type": "database", "db_type": "mongodb"},
    {"id": "supabase-db",  "name": "Supabase Database", "icon": "⚡", "url_hint": "", "category": "Database",       "auth_type": "database", "db_type": "postgresql"},

    # ── Data Warehouses (database form + extra fields) ──
    {"id": "snowflake",    "name": "Snowflake",         "icon": "❄️", "url_hint": "", "category": "Data Warehouse", "auth_type": "database", "db_type": "snowflake",
     "auth_schema": [
         {"key": "account", "label": "Account", "type": "text", "required": True, "placeholder": "xy12345.us-east-1"},
         {"key": "warehouse", "label": "Warehouse", "type": "text", "required": True, "placeholder": "COMPUTE_WH"},
         {"key": "schema", "label": "Schema", "type": "text", "required": False, "placeholder": "PUBLIC"},
     ]},
    {"id": "bigquery",     "name": "BigQuery",          "icon": "📊", "url_hint": "", "category": "Data Warehouse", "auth_type": "database", "db_type": "bigquery",
     "auth_schema": [
         {"key": "project_id", "label": "Project ID", "type": "text", "required": True, "placeholder": "my-gcp-project"},
         {"key": "credentials_json", "label": "Service Account JSON", "type": "textarea", "required": True, "placeholder": "{...}"},
     ]},

    # ── Custom (user-defined — works for ANY system) ──
    {"id": "custom",       "name": "Custom System",      "icon": "🔌", "url_hint": "", "category": "Custom",        "auth_type": "api_key"},
]

# Systems that are CRM-type — these get an MCPConnection record so the
# 8-node pipeline can access them on every ticket.
CRM_SYSTEM_IDS = {"hubspot", "zendesk", "salesforce", "freshdesk", "zoho", "pipedrive", "custom"}

# Systems that are database-type — these get a DBConnection record +
# Superglue auto-reads the schema + generates query tools.
DATABASE_SYSTEM_IDS = {"postgres", "mysql", "mongodb", "snowflake", "bigquery", "supabase-db"}

def _provider_test_catalog_key(system_id: str) -> str:
    """Map dashboard aliases onto the existing provider health checks."""
    return "smtp" if system_id == "custom-smtp" else system_id


def _normalize_razorpay_credentials(credentials: Dict[str, Any]) -> Dict[str, Any]:
    """Accept the dashboard and manual catalogue credential field names."""
    values = dict(credentials or {})
    if values.get("key_id"):
        key_id = values.get("key_id")
        key_secret = values.get("api_key") or values.get("api_secret") or values.get("key_secret")
    else:
        key_id = values.get("api_key")
        key_secret = values.get("api_secret") or values.get("key_secret")
    return {
        "api_key": str(key_id or ""),
        "api_secret": str(key_secret or ""),
    }



# ── Pydantic models ───────────────────────────────────────────────────

class CreateSystemRequest(BaseModel):
    system_id: str = Field(..., description="System type ID (e.g. 'shopify', 'postgres') or custom slug")
    name: str = Field(..., description="Human-readable name (e.g. 'My Shopify Store', 'Payment Database')")
    url: str = Field(default="", description="Base URL of the external system (empty for databases)")
    credentials: Optional[Dict[str, Any]] = Field(default=None, description="Auth credentials (api_key, token, etc.)")
    metadata: Optional[Dict[str, Any]] = Field(default=None, description="Freeform metadata")
    icon: str = Field(default="", description="Emoji icon")
    specific_instructions: str = Field(default="", description="Notes for Superglue's LLM")
    # Database-specific fields (only used when system_id is in DATABASE_SYSTEM_IDS)
    db_type: Optional[str] = Field(default=None, description="Database type: postgresql, mysql, mongodb, snowflake, bigquery")
    db_host: Optional[str] = Field(default=None, description="Database host (e.g. mydb.company.com)")
    db_port: Optional[int] = Field(default=None, description="Database port (e.g. 5432)")
    db_name: Optional[str] = Field(default=None, description="Database name")
    db_username: Optional[str] = Field(default=None, description="Database username (should be read-only)")
    db_password: Optional[str] = Field(default=None, description="Database password")


class SystemResponse(BaseModel):
    id: str
    name: str
    url: str
    icon: str = ""
    credentials: Dict[str, Any] = {}
    metadata: Dict[str, Any] = {}
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class ListSystemsResponse(BaseModel):
    success: bool
    systems: List[SystemResponse]
    count: int


class CatalogResponse(BaseModel):
    success: bool
    systems: List[Dict[str, Any]]


# ── Endpoints ─────────────────────────────────────────────────────────

@router.get("/systems/catalog", response_model=CatalogResponse)
async def get_catalog() -> CatalogResponse:
    """List popular systems users can connect (curated catalog).

    No auth required — this is just a static catalog for the UI.
    """
    return CatalogResponse(success=True, systems=POPULAR_SYSTEMS)


@router.get("/systems", response_model=ListSystemsResponse)
async def list_systems(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ListSystemsResponse:
    """List this tenant's locally registered integrations without leaking other tenants."""
    tenant_id = str(user.company_id)
    shared_ids = {item["id"] for item in POPULAR_SYSTEMS if item["id"] != "custom"}
    rows = db.query(Integration).filter(
        Integration.company_id == tenant_id,
    ).order_by(Integration.created_at.asc()).all()

    systems = []
    for row in rows:
        is_shared = row.integration_type in shared_ids
        result = await superglue_client.get_system(
            row.integration_type,
            tenant_id=tenant_id,
        )
        data = result.get("data", {}) if result.get("success") else {}
        metadata = dict(data.get("metadata") or {})
        metadata["local_status"] = row.status
        created_at = data.get("createdAt") or row.created_at
        updated_at = data.get("updatedAt") or row.updated_at
        systems.append(SystemResponse(
            id=row.integration_type,
            name=data.get("name") or row.name or row.integration_type,
            url=data.get("url") or "",
            icon=data.get("icon") or "",
            credentials={},
            metadata=metadata,
            created_at=created_at.isoformat() if isinstance(created_at, datetime) else created_at,
            updated_at=updated_at.isoformat() if isinstance(updated_at, datetime) else updated_at,
        ))
    return ListSystemsResponse(success=True, systems=systems, count=len(systems))


@router.post("/systems", response_model=SystemResponse, status_code=201)
async def create_system(
    req: CreateSystemRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SystemResponse:
    """Connect a new system via Superglue.

    For CRM-type systems: also creates an MCPConnection record.
    For database-type systems: also creates a DBConnection record (read-only enforced).
    For ALL systems: creates an Integration record (local tracking).

    BC-001: Scoped to user's company_id. System ID is namespaced as
    tenant_{company_id}__{system_id} to prevent cross-tenant access.
    """
    if not superglue_client.is_configured():
        raise HTTPException(status_code=503, detail="Superglue is not configured on the server")

    tenant_id = str(user.company_id)
    is_database = req.system_id in DATABASE_SYSTEM_IDS

    system_definition = next(
        (item for item in POPULAR_SYSTEMS if item["id"] == req.system_id),
        {},
    )
    if req.metadata is None:
        req.metadata = {}
    # Curated providers always use the server-owned auth method. Custom
    # providers may use the auth method discovered by Superglue.
    auth_type = system_definition.get("auth_type") or str(req.metadata.get("auth_type") or "api_key")
    if not system_definition and req.metadata.get("custom_provider"):
        if auth_type == "oauth":
            raise HTTPException(
                status_code=422,
                detail="Custom OAuth providers need a provider-specific OAuth setup. Use a built-in OAuth connector when available.",
            )
        test_url = str(req.metadata.get("test_url") or "")
        if not test_url.startswith("https://"):
            raise HTTPException(
                status_code=422,
                detail="A provider-specific HTTPS test endpoint is required before this custom integration can be verified.",
            )
    req.metadata["auth_type"] = auth_type
    has_provider_credentials = any(
        str(value).strip() for value in (req.credentials or {}).values() if value is not None
    )
    if not is_database and auth_type != "oauth" and not has_provider_credentials:
        raise HTTPException(
            status_code=422,
            detail="Provider credentials are required for this integration.",
        )

    # For databases, build the URL + credentials from the DB-specific fields
    if is_database:
        db_type = req.db_type or "postgresql"
        missing_database_fields = (
            not req.db_host
            or not req.db_name
            or (db_type != "bigquery" and not req.db_username)
        )
        if missing_database_fields:
            raise HTTPException(
                status_code=400,
                detail="Database connections require host and database name; username is also required except for BigQuery service accounts.",
            )
        # Superglue resolves <<systemId_secretName>> placeholders from the
        # tenant-owned encrypted connection. Never embed DB passwords in URLs.
        db_port = req.db_port or (443 if db_type in {"snowflake", "bigquery"} else 5432)
        db_credentials = dict(req.credentials or {})
        db_credentials.update({
            "db_type": db_type,
            "host": req.db_host,
            "port": db_port,
            "database": req.db_name,
            "username": req.db_username or "",
            "password": req.db_password or "",
            "readonly": True,
        })
        if db_type in {"postgres", "postgresql"}:
            req.url = (
                f"postgresql://<<{req.system_id}_username>>:<<{req.system_id}_password>>"
                f"@{req.db_host}:{db_port}/{req.db_name}"
            )
        elif db_type == "mysql":
            req.url = (
                f"mysql://<<{req.system_id}_username>>:<<{req.system_id}_password>>"
                f"@{req.db_host}:{db_port}/{req.db_name}"
            )
        elif db_type == "mongodb":
            req.url = (
                f"mongodb://<<{req.system_id}_username>>:<<{req.system_id}_password>>"
                f"@{req.db_host}:{db_port}/{req.db_name}?authSource=admin"
            )
        elif db_type == "snowflake":
            db_credentials["account"] = req.db_host
            db_credentials["warehouse"] = db_credentials.get("warehouse", "")
            db_credentials["schema"] = db_credentials.get("schema", "")
            req.url = (
                f"snowflake://<<{req.system_id}_username>>:<<{req.system_id}_password>>"
                f"@<<{req.system_id}_account>>/?warehouse=<<{req.system_id}_warehouse>>"
                f"&database={req.db_name}&schema=<<{req.system_id}_schema>>"
            )
        elif db_type == "bigquery":
            req.url = f"bigquery://<<{req.system_id}_project_id>>"
        else:
            raise HTTPException(status_code=422, detail="Unsupported database connector type")
        req.credentials = db_credentials
        # Tell Superglue this is a database — it will auto-read the schema
        if not req.metadata:
            req.metadata = {}
        req.metadata["system_type"] = "database"
        req.metadata["db_type"] = db_type

    # Provision a separate Superglue service account for each tenant. The
    # global admin token must never own customer credentials or OAuth tokens.
    from app.core.superglue_tenant_accounts import get_or_create_tenant_account
    tenant_account = await get_or_create_tenant_account(db, tenant_id)
    if not tenant_account.get("success"):
        raise HTTPException(
            status_code=503,
            detail=tenant_account.get("error", "Could not provision integration credentials"),
        )

    if not req.metadata:
        req.metadata = {}
    req.metadata["auth_type"] = auth_type

    shared_system_ids = {item["id"] for item in POPULAR_SYSTEMS if item["id"] != "custom"}
    is_shared_system = req.system_id in shared_system_ids
    if is_database:
        # The shared system definition is generic; the tenant-specific URL
        # and credentials are stored on that tenant's service-account connection.
        definition_url = f"{req.db_type or 'postgresql'}://localhost:{req.db_port or 5432}/{req.db_name}"
    else:
        definition_url = (
            req.url if auth_type == "smtp"
            else system_definition.get("url_hint") or req.url
        )

    result = await superglue_client.create_system(
        system_id=req.system_id,
        name=system_definition.get("name") or req.name,
        url=definition_url,
        tenant_id=tenant_id,
        credentials=req.credentials,
        metadata=req.metadata,
        icon=req.icon or system_definition.get("icon", ""),
        specific_instructions=req.specific_instructions,
        customer_api_key=tenant_account["api_key"],
        credential_url=req.url,
        template_id=req.system_id if is_shared_system and auth_type in {"oauth", "api_key"} else None,
    )
    if not result.get("success"):
        raw_error = str(result.get("error", "unknown"))
        logger.error(
            "superglue_create_failed system=%s tenant=%s error=%.300s",
            req.system_id, tenant_id, raw_error,
        )
        # Upstream failures can be entire HTML error pages — never show those
        # to users. Log the full detail, return one clean readable line.
        if "<" in raw_error and ">" in raw_error:
            detail = "The integration service is temporarily unavailable. Please try again in a few minutes."
        else:
            detail = f"Could not connect {req.name}: {raw_error[:200]}"
        raise HTTPException(status_code=502, detail=detail)

    # Save EVERY connection to the Integration table (local DB record).
    _upsert_integration(
        db=db,
        company_id=tenant_id,
        integration_type=req.system_id,
        name=req.name,
        credentials=req.credentials,
        settings=req.metadata or {},
        status="pending_oauth" if auth_type == "oauth" else "pending",
    )

    # If this is a CRM system, ALSO register an MCPConnection
    is_crm = req.system_id in CRM_SYSTEM_IDS or (req.metadata or {}).get("is_crm", False)
    if is_crm:
        _upsert_mcp_connection(
            db=db,
            company_id=tenant_id,
            name=req.name,
            server_url=req.url,
            auth_token=(req.credentials.get("api_key") or req.credentials.get("access_token") or req.credentials.get("token")) if req.credentials else None,
            system_id=req.system_id,
            # MCP must not expose an API-key integration until the provider
            # health check has succeeded.
            status="pending_oauth" if auth_type == "oauth" else "pending",
        )

    # If this is a database, ALSO save to DBConnection table (read-only enforced)
    if is_database:
        db_conn = _upsert_db_connection(
            db=db,
            company_id=tenant_id,
            name=req.name,
            db_type=req.db_type or "postgresql",
            db_host=req.db_host,
            db_port=db_port,
            db_name=req.db_name,
            db_username=req.db_username,
            db_password=req.db_password,
            system_id=req.system_id,
            connection_config=req.credentials,
        )
        # Schema discovery is part of connection setup, not a later manual step.
        schema_discovery = await _discover_db_schema_for_connection(
            db=db,
            db_conn=db_conn,
            tenant_id=tenant_id,
            connection_config=req.credentials,
        )

    data = result.get("data", {})
    response_metadata = dict(data.get("metadata") or req.metadata or {})
    if is_database:
        from app.core.schema_metadata import count_schema_objects

        response_metadata["schema_discovery"] = {
            "status": "verified" if schema_discovery.get("success") else "pending",
            "table_count": count_schema_objects(schema_discovery.get("schema") or {}, "tables"),
            "error": schema_discovery.get("error"),
        }
    return SystemResponse(
        id=req.system_id,  # return the clean (non-namespaced) ID
        name=data.get("name", req.name),
        url=data.get("url", req.url),
        icon=data.get("icon", req.icon),
        credentials={},
        metadata=response_metadata,
        created_at=data.get("createdAt") or data.get("created_at"),
        updated_at=data.get("updatedAt") or data.get("updated_at"),
    )


@router.get("/systems/{system_id}", response_model=SystemResponse)
async def get_system(
    system_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SystemResponse:
    """Get details of one connected system after tenant ownership validation."""
    tenant_id = str(user.company_id)
    integration = db.query(Integration).filter(
        Integration.company_id == tenant_id,
        Integration.integration_type == system_id,
    ).first()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")
    is_shared = system_id in {item["id"] for item in POPULAR_SYSTEMS if item["id"] != "custom"}
    result = await superglue_client.get_system(
        system_id,
        tenant_id=tenant_id,
    )
    if not result.get("success"):
        raise HTTPException(status_code=404, detail=result.get("error", "System not found"))

    data = result.get("data", {})
    return SystemResponse(
        id=system_id,
        name=data.get("name", ""),
        url=data.get("url", ""),
        icon=data.get("icon", ""),
        credentials={},
        metadata=data.get("metadata", {}),
        created_at=data.get("createdAt") or data.get("created_at"),
        updated_at=data.get("updatedAt") or data.get("updated_at"),
    )


async def _revoke_tenant_integration(
    system_id: str,
    user: User,
    db: Session,
    preserve_integration: bool = False,
) -> Dict[str, Any]:
    """Revoke provider access and clean tenant rows before reporting disconnect."""
    tenant_id = str(user.company_id)
    from app.services.integration_service import IntegrationService

    integration = db.query(Integration).filter(
        Integration.company_id == tenant_id,
        Integration.integration_type == system_id,
    ).first()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")

    # Disable credential lookup before starting local cleanup or the remote call.
    integration.status = "disconnect_pending"
    integration.error_message = None
    IntegrationService.set_database_connection_status(
        db, tenant_id, integration.name, "disconnect_pending"
    )
    db.commit()

    try:
        from app.core.integration_disconnect_handler import get_integration_disconnect_handler

        cleanup = get_integration_disconnect_handler().disconnect_integration(
            company_id=tenant_id,
            integration_id=integration.id,
            integration_name=system_id,
            reason="user_action",
        )
    except Exception:
        cleanup = {"success": False, "cleanup_steps": []}

    if not cleanup.get("success"):
        integration.status = "revocation_failed"
        integration.error_message = "Local disconnect cleanup failed; provider revocation was not attempted."
        IntegrationService.set_database_connection_status(
            db, tenant_id, integration.name, "revocation_failed"
        )
        db.commit()
        raise HTTPException(status_code=502, detail="Local cleanup failed; the integration remains disabled.")

    is_shared = system_id in {item["id"] for item in POPULAR_SYSTEMS if item["id"] != "custom"}
    remote_result = (
        await superglue_client.delete_tenant_credentials(system_id, tenant_id)
        if is_shared
        else await superglue_client.delete_system(system_id, tenant_id=tenant_id)
    )
    if not remote_result.get("success"):
        integration.status = "revocation_failed"
        integration.error_message = "Remote provider revocation failed; the integration remains disabled."
        IntegrationService.set_database_connection_status(
            db, tenant_id, integration.name, "revocation_failed"
        )
        db.commit()
        raise HTTPException(status_code=502, detail="Provider revocation failed; the integration remains disabled.")

    integration_name = integration.name
    try:
        # Remove tenant-owned auxiliary records in the same transaction.
        if system_id in CRM_SYSTEM_IDS:
            mcp = db.query(MCPConnection).filter(
                MCPConnection.company_id == tenant_id,
                MCPConnection.name.like(f"%({system_id})"),
            ).first()
            if mcp:
                db.delete(mcp)

        if system_id in DATABASE_SYSTEM_IDS:
            db_conn = db.query(DBConnection).filter(
                DBConnection.company_id == tenant_id,
                DBConnection.name == integration_name,
            ).first()
            if db_conn:
                db.delete(db_conn)

        if preserve_integration:
            # POST disconnect keeps a durable, credential-free disconnected row.
            integration.status = "disconnected"
            integration.credentials_encrypted = None
            integration.error_message = None
            integration.updated_at = datetime.now(timezone.utc)
        else:
            # DELETE removes the integration only after provider revocation.
            db.delete(integration)
        db.commit()
    except Exception:
        db.rollback()
        # The remote side is already revoked, but the local cleanup did not
        # complete. Keep the row disabled for manual reconciliation.
        remaining = db.query(Integration).filter(
            Integration.company_id == tenant_id,
            Integration.integration_type == system_id,
        ).first()
        if remaining:
            remaining.status = "revocation_failed"
            remaining.error_message = "Remote access was revoked, but local cleanup failed; manual reconciliation is required."
            IntegrationService.set_database_connection_status(
                db, tenant_id, integration_name, "revocation_failed"
            )
            db.commit()
        raise HTTPException(status_code=502, detail="Remote access was revoked, but local cleanup failed.")

    try:
        from app.services.integration_cache_service import IntegrationCacheService

        cache_svc = IntegrationCacheService(company_id=tenant_id)
        await cache_svc.invalidate_on_disconnect(system_id)
    except Exception:
        pass

    return {
        "success": True,
        "status": "disconnected",
        "integration_id": integration.id if preserve_integration else None,
        "cleanup_steps": cleanup.get("cleanup_steps", []),
    }


@router.delete("/systems/{system_id}")
async def delete_system(
    system_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Revoke provider access and remove local records only after success."""
    return await _revoke_tenant_integration(
        system_id=system_id,
        user=user,
        db=db,
        preserve_integration=False,
    )

# ── Verify endpoint ────────────────────────────────────────────────────


class VerifyResponse(BaseModel):
    verified: bool
    superglue_ok: bool
    mcp_registered: bool
    system_id: str
    name: str
    url: str
    message: str


@router.post("/systems/{system_id}/verify", response_model=VerifyResponse)
async def verify_system(
    system_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VerifyResponse:
    """Check Superglue registration AND previously verified provider access.

    A Superglue system record alone is not proof that provider credentials work.
    The /test endpoint performs the real provider/database check and marks the
    local Integration/DBConnection record verified.
    """
    tenant_id = str(user.company_id)
    sg_result = await superglue_client.get_system(system_id, tenant_id=tenant_id)
    if not sg_result.get("success"):
        return VerifyResponse(
            verified=False,
            superglue_ok=False,
            mcp_registered=False,
            system_id=system_id,
            name="",
            url="",
            message=f"System not found in Superglue: {sg_result.get('error', 'unknown')}",
        )

    data = sg_result.get("data", {})
    name = data.get("name", system_id)
    url = data.get("url", "")
    integration = db.query(Integration).filter(
        Integration.company_id == tenant_id,
        Integration.integration_type == system_id,
    ).first()

    if system_id in DATABASE_SYSTEM_IDS:
        db_conn = db.query(DBConnection).filter(
            DBConnection.company_id == tenant_id,
            DBConnection.name == (integration.name if integration else ""),
        ).first()
        provider_verified = bool(db_conn and db_conn.status == "verified" and db_conn.schema_analysis)
    else:
        provider_verified = bool(
            integration and integration.status in ("active", "verified")
        )

    is_crm = system_id in CRM_SYSTEM_IDS
    mcp_registered = False
    if is_crm and provider_verified:
        mcp = db.query(MCPConnection).filter(
            MCPConnection.company_id == tenant_id,
            MCPConnection.name.like(f"%({system_id})"),
        ).first()
        if not mcp:
            from app.services.integration_service import IntegrationService

            credentials = IntegrationService._parse_json(
                integration.credentials_encrypted if integration else None
            ) or {}
            auth_token = (
                credentials.get("api_key")
                or credentials.get("access_token")
                or credentials.get("token")
            )
            _upsert_mcp_connection(
                db=db,
                company_id=tenant_id,
                name=name,
                server_url=url,
                auth_token=auth_token,
                system_id=system_id,
            )
            mcp = db.query(MCPConnection).filter(
                MCPConnection.company_id == tenant_id,
                MCPConnection.name.like(f"%({system_id})"),
            ).first()
        mcp_registered = mcp is not None

    verified = bool(provider_verified and (not is_crm or mcp_registered))
    message = (
        "Provider credentials and local connection records are verified."
        if verified else
        "System exists in Superglue, but provider credentials or database schema have not been verified. Run the connection test first."
    )
    return VerifyResponse(
        verified=verified,
        superglue_ok=True,
        mcp_registered=mcp_registered,
        system_id=system_id,
        name=name,
        url=url,
        message=message,
    )


# ── Helper: upsert MCPConnection ──────────────────────────────────────


def _upsert_mcp_connection(
    db: Session,
    company_id: str,
    name: str,
    server_url: str,
    auth_token: Optional[str],
    system_id: str,
    status: str = "connected",
) -> MCPConnection:
    """Create or update an MCPConnection record for a CRM system.

    The name is stored as "{display_name} ({system_id})" so we can find
    it later by system_id suffix.
    """
    full_name = f"{name} ({system_id})"
    # Find existing by company + name suffix
    mcp = db.query(MCPConnection).filter(
        MCPConnection.company_id == company_id,
        MCPConnection.name == full_name,
    ).first()

    if mcp:
        # Update existing
        mcp.server_url = server_url
        if auth_token:
            mcp.auth_token_encrypted = encrypt_token(auth_token)
        mcp.status = status
        mcp.capabilities = json.dumps(["crm"])
    else:
        # Create new
        mcp = MCPConnection(
            company_id=company_id,
            name=full_name,
            server_url=server_url,
            auth_token_encrypted=encrypt_token(auth_token) if auth_token else None,
            status=status,
            capabilities=json.dumps(["crm"]),
        )
        db.add(mcp)

    db.commit()
    db.refresh(mcp)
    return mcp


def _set_mcp_connection_status(
    db: Session,
    integration: Optional[Integration],
    system_id: str,
    status: str,
) -> None:
    if not integration:
        return
    connection = db.query(MCPConnection).filter(
        MCPConnection.company_id == str(integration.company_id),
        MCPConnection.name == f"{integration.name} ({system_id})",
    ).first()
    if connection:
        connection.status = status
        db.commit()


# ── Helper: upsert Integration (local DB record for every connection) ──


def _upsert_integration(
    db: Session,
    company_id: str,
    integration_type: str,
    name: str,
    credentials: Optional[Dict[str, Any]] = None,
    settings: Optional[Dict[str, Any]] = None,
    status: str = "connected",
) -> Integration:
    """Create or update an Integration record.

    Every Superglue connection (CRM and non-CRM) is recorded here so PARWA
    can query a tenant's integrations locally without calling Superglue.
    This persists across logins — when the user comes back, their
    integrations are still listed.

    The (company_id, integration_type) pair is the natural key — if a
    tenant reconnects the same integration type, we update instead of
    creating a duplicate.
    """
    integration = db.query(Integration).filter(
        Integration.company_id == company_id,
        Integration.integration_type == integration_type,
    ).first()

    # Encrypt credentials if provided
    creds_encrypted = None
    if credentials is not None:
        # Store the whole credentials dict as encrypted JSON. An empty OAuth
        # dict intentionally clears any stale API-key credentials on reconnect.
        creds_encrypted = encrypt_token(json.dumps(credentials))

    settings_json = json.dumps(settings or {})

    if integration:
        # Update existing
        integration.name = name
        integration.status = status
        if credentials is not None:
            integration.credentials_encrypted = creds_encrypted
        integration.settings = settings_json
        integration.error_message = None
    else:
        # Create new
        integration = Integration(
            company_id=company_id,
            integration_type=integration_type,
            name=name,
            status=status,
            credentials_encrypted=creds_encrypted,
            settings=settings_json,
        )
        db.add(integration)

    db.commit()
    db.refresh(integration)
    return integration


# ── Managed OAuth: explicit customer consent, tenant-scoped credentials ──


class OAuthStartResponse(BaseModel):
    authorization_url: str


class OAuthStatusResponse(BaseModel):
    system_id: str
    connected: bool
    status: str
    message: str


@router.post("/systems/{system_id}/oauth/start", response_model=OAuthStartResponse)
async def start_system_oauth(
    system_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OAuthStartResponse:
    """Start a Superglue-managed OAuth exchange for the authenticated tenant."""
    tenant_id = str(user.company_id)
    integration = db.query(Integration).filter(
        Integration.company_id == tenant_id,
        Integration.integration_type == system_id,
    ).first()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration has not been created")

    definition = next((item for item in POPULAR_SYSTEMS if item["id"] == system_id), None)
    if not definition or definition.get("auth_type") != "oauth":
        raise HTTPException(status_code=400, detail="This integration does not use OAuth")

    result = await superglue_client.start_oauth_exchange(
        system_id=system_id,
        tenant_id=tenant_id,
    )
    if not result.get("success"):
        raise HTTPException(
            status_code=502,
            detail=result.get("error", "Could not start provider authorization"),
        )
    integration.status = "pending_oauth"
    integration.error_message = None
    db.commit()
    return OAuthStartResponse(authorization_url=result["authorization_url"])


@router.get("/systems/{system_id}/oauth/status", response_model=OAuthStatusResponse)
async def get_system_oauth_status(
    system_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OAuthStatusResponse:
    """Poll Superglue's tenant credential store; never expose OAuth tokens."""
    tenant_id = str(user.company_id)
    integration = db.query(Integration).filter(
        Integration.company_id == tenant_id,
        Integration.integration_type == system_id,
    ).first()
    if not integration:
        raise HTTPException(status_code=404, detail="Integration not found")

    result = await superglue_client.check_oauth_credentials(
        system_id=system_id,
        tenant_id=tenant_id,
    )
    connected = result.get("success") is True and result.get("connected") is True
    if connected:
        integration.status = "verified"
        integration.error_message = None
        integration.last_sync = datetime.now(timezone.utc)
        mcp_connection = db.query(MCPConnection).filter(
            MCPConnection.company_id == tenant_id,
            MCPConnection.name == f"{integration.name} ({system_id})",
        ).first()
        if mcp_connection:
            mcp_connection.status = "connected"
    elif integration.status != "verified":
        integration.status = "pending_oauth"
        integration.error_message = result.get("error")
    db.commit()

    return OAuthStatusResponse(
        system_id=system_id,
        connected=connected,
        status=integration.status,
        message=(
            "Provider account authorized and credentials stored securely"
            if connected else result.get("error") or "Waiting for provider authorization"
        ),
    )


# ── Test endpoint: real credential verification ───────────────────────


class TestResponse(BaseModel):