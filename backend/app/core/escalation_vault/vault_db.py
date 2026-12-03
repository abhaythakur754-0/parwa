"""
Escalation Vault — tenant-isolated persistence

Production uses the restricted PostgreSQL role shared with Jarvis storage.
Every query runs in a transaction with a transaction-local tenant and forced
RLS. In-memory persistence is permitted only outside production.

Table: parwa_escalation_vault
"""
from __future__ import annotations

import json
import asyncio
import logging
import os
import threading
import time
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from urllib.parse import parse_qsl
from typing import Any, Dict, List, Optional

logger = logging.getLogger("parwa.escalation_vault")

# ── Config ────────────────────────────────────────────────────

def _get_storage_config():
    try:
        # Use the single connection resolver shared with Jarvis collections so
        # the vault derives the same restricted Session Pooler URL and password.
        from app.core.jarvis_pipeline.jarvis_storage import _get_config
        return _get_config()
    except Exception:
        environment = os.environ.get("ENVIRONMENT", "development").lower()
        return os.environ.get("JARVIS_DATABASE_URL", ""), environment == "production"


JARVIS_DATABASE_URL, IS_PRODUCTION = _get_storage_config()

TABLE_VAULT = "parwa_escalation_vault"

# Escalation source identifiers
SOURCE_NODE_8 = "node_8_super_node"
SOURCE_NODE_2 = "node_2_paused"
SOURCE_NODE_1 = "node_1_rejected"
SOURCE_NODE_1_AGENT_REQUEST = "node_1_agent_creation"

# Human status flow
HUMAN_PENDING = "pending"
HUMAN_GUIDANCE_PROVIDED = "guidance_provided"
HUMAN_PROCESSING = "processing"   # BC-016: atomically claimed by an agent
HUMAN_RESOLVED = "resolved"

# Reprocess status flow
REPROCESS_PENDING = "pending"
REPROCESS_PROCESSING = "processing"
REPROCESS_DONE = "done"
REPROCESS_FAILED = "failed"
# BC-017: New terminal state when AI has exhausted MAX_GUIDANCE_RETRIES
# attempts and cannot meet the quality threshold. When this state is set,
# the guidance flow fires push_permanent_failure_to_crm() which resets
# the CRM ticket back to "open"/"new" so the human queue picks it up
# fresh. Vault human_status is also moved to HUMAN_RESOLVED because
# CRM is now the source of truth again.
REPROCESS_EXHAUSTED = "exhausted"

# CRM push status
CRM_PENDING = "pending"
CRM_UPDATED = "updated"
CRM_FAILED = "failed"


# ── BC-016: Atomic claim state ──────────────────────────────────
# When an agent claims an escalation, we set human_status=processing
# and record claimed_by_agent_id + claimed_at. The claim is atomic —
# only the first agent wins; subsequent claimants get claim=False.

HUMAN_CLAIMABLE = "pending"   # same as HUMAN_PENDING — only pending escalations can be claimed


# ═══════════════════════════════════════════════════════════════
# ABSTRACT BASE
# ═══════════════════════════════════════════════════════════════

class VaultStorageBackend(ABC):
    """Abstract vault storage backend. All methods are async."""

    @abstractmethod
    async def save_escalation(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Save a new escalation to the vault. Returns the saved record."""
        ...

    @abstractmethod
    async def get_escalation(self, escalation_id: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get escalation by ID."""
        ...

    @abstractmethod
    async def get_escalation_by_ticket(self, ticket_id: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get escalation by original PARWA ticket ID."""
        ...

    @abstractmethod
    async def get_escalation_by_notification(self, notification_key: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get escalation by PARWA-NFY notification key."""
        ...

    @abstractmethod
    async def get_pending_resumes(self, tenant_id: str) -> List[Dict[str, Any]]:
        """Get escalations that have human guidance but haven't been reprocessed."""
        ...

    @abstractmethod
    async def update_human_guidance(
        self, escalation_id: str, guidance: str, source: str = "jarvis_chat",
        tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Update human guidance for an escalation."""
        ...

    @abstractmethod
    async def update_reprocess_result(
        self, escalation_id: str, result: str, quality_score: float,
        technique_log: Optional[List[Dict]] = None,
        tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Save the resume pipeline result."""
        ...

    @abstractmethod
    async def update_reprocess_status_direct(
        self, escalation_id: str, status: str, tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Directly update reprocess_status (e.g. to FAILED after initial DONE)."""
        ...

    @abstractmethod
    async def increment_reprocess_attempts(
        self, escalation_id: str, tenant_id: Optional[str] = None,
    ) -> int:
        """BC-017: Atomically increment the reprocess_attempts counter.

        Called once per guidance-flow run. Returns the new counter value
        (after increment). The guidance flow uses this to detect when
        MAX_GUIDANCE_RETRIES has been exceeded and trigger the
        permanent-failure CRM push path.
        """
        ...

    @abstractmethod
    async def update_crm_status(
        self, escalation_id: str, status: str, crm_ticket_id: str = "",
        crm_response: Optional[Dict] = None, tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Update CRM push-back status."""
        ...

    @abstractmethod
    async def claim_escalation(
        self, escalation_id: str, agent_id: str, tenant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """BC-016: Atomically claim an escalation for human processing.

        Only succeeds if escalation is currently in HUMAN_PENDING status.
        Sets human_status=HUMAN_PROCESSING, claimed_by_agent_id=agent_id,
        claimed_at=now. Subsequent claimants get success=False.

        Args:
            escalation_id: The escalation to claim.
            agent_id: The human agent claiming it (user_id from auth).

        Returns:
            {
                "success": True/False,
                "escalation_id": str,
                "claimed_by": Optional[str],   # agent_id if success, else current claimer
                "reason": str,                 # "claimed" / "already_claimed" / "not_found" / "not_pending"
            }
        """
        ...

    @abstractmethod
    async def list_escalations(
        self, tenant_id: str,
        human_status: Optional[str] = None,
        reprocess_status: Optional[str] = None,
        limit: int = 50,
        exclude_processing: bool = True,
    ) -> List[Dict[str, Any]]:
        """List escalations with optional filters.

        BC-016: exclude_processing defaults to True — escalations currently
        being worked by another agent (human_status=processing) are hidden
        from the default queue so two agents never see the same ticket.
        Pass exclude_processing=False to see the full queue (admin view).
        """
        ...

    @abstractmethod
    async def get_vault_stats(self, tenant_id: str) -> Dict[str, Any]:
        """Get vault statistics for a tenant."""
        ...


# ═══════════════════════════════════════════════════════════════
# IN-MEMORY BACKEND
# ═══════════════════════════════════════════════════════════════

class InMemoryVaultDB(VaultStorageBackend):
    """In-memory vault storage. Thread-safe for dev/testing."""

    def __init__(self):
        self._vault: List[Dict[str, Any]] = []
        self._lock = threading.Lock()

    async def save_escalation(self, data: Dict[str, Any]) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        record = {
            "escalation_id": data.get("escalation_id", str(uuid.uuid4())),
            "tenant_id": data.get("tenant_id", ""),
            "original_ticket_id": data.get("original_ticket_id", ""),
            "notification_key": data.get("notification_key", ""),
            "escalation_source": data.get("escalation_source", SOURCE_NODE_8),

            # ── Saved Pipeline State ──
            "original_query": data.get("original_query", ""),
            "ticket_type": data.get("ticket_type", ""),
            "complexity": data.get("complexity", ""),
            "required_action": data.get("required_action", ""),
            "action_details": data.get("action_details", {}),
            "knowledge_context": data.get("knowledge_context", []),
            "crm_data": data.get("crm_data", {}),
            "customer_context": data.get("customer_context", {}),
            "previous_attempts": data.get("previous_attempts", []),
            "failure_analysis": data.get("failure_analysis", ""),
            "quality_score": data.get("quality_score", 0.0),
            "technique_log": data.get("technique_log", []),
            "variant_tier": data.get("variant_tier", "parwa"),
            "wiki_section_c": data.get("wiki_section_c", []),
            "wiki_patterns": data.get("wiki_patterns", []),
            "escalation_context": data.get("escalation_context", {}),
            "combined_answer": data.get("combined_answer", ""),
            "formatted_response": data.get("formatted_response", ""),

            # ── Human Input ──
            "human_guidance": "",
            "human_status": HUMAN_PENDING,
            "guidance_timestamp": None,
            "guidance_source": None,
            # BC-016: atomic claim fields
            "claimed_by_agent_id": None,
            "claimed_at": None,

            # ── Re-processing ──
            "reprocess_status": REPROCESS_PENDING,
            "reprocess_result": "",
            "reprocess_quality_score": None,
            "reprocess_technique_log": [],
            "reprocess_started_at": None,
            "reprocess_completed_at": None,
            # BC-017: per-escalation attempt counter for guidance flow.
            # Incremented once per guidance run; when it exceeds
            # GUIDANCE_MAX_RETRIES, the flow fires push_permanent_failure
            # and sets reprocess_status = REPROCESS_EXHAUSTED.
            "reprocess_attempts": 0,

            # ── CRM Round-Trip ──
            "crm_ticket_id": data.get("crm_ticket_id", ""),
            "crm_provider": data.get("crm_provider", ""),
            "crm_status": CRM_PENDING,
            "crm_updated_at": None,
            "crm_response": None,

            # ── Metadata ──
            "created_at": now,
            "updated_at": now,
        }
        with self._lock:
            self._vault.append(record)
        logger.info("Vault SAVE: escalation=%s ticket=%s key=%s",
                     record["escalation_id"][:8], record["original_ticket_id"],
                     record["notification_key"])
        return record

    def _find(self, key: str, field: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        for r in self._vault:
            if r[field] == key and (tenant_id is None or r.get("tenant_id") == tenant_id):
                return r
        return None

    async def get_escalation(self, escalation_id: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        return self._find(escalation_id, "escalation_id", tenant_id)

    async def get_escalation_by_ticket(self, ticket_id: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        return self._find(ticket_id, "original_ticket_id", tenant_id)

    async def get_escalation_by_notification(self, notification_key: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        return self._find(notification_key, "notification_key", tenant_id)

    async def get_pending_resumes(self, tenant_id: str) -> List[Dict[str, Any]]:
        return [
            r for r in self._vault
            if r["tenant_id"] == tenant_id
            and r["human_status"] == HUMAN_GUIDANCE_PROVIDED
            and r["reprocess_status"] == REPROCESS_PENDING
        ]

    async def update_human_guidance(
        self, escalation_id: str, guidance: str, source: str = "jarvis_chat",
        tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._find(escalation_id, "escalation_id", tenant_id)
            if not record:
                return None
            now = datetime.now(timezone.utc).isoformat()
            record["human_guidance"] = guidance
            record["human_status"] = HUMAN_GUIDANCE_PROVIDED
            record["guidance_timestamp"] = now
            record["guidance_source"] = source
            record["updated_at"] = now
            logger.info("Vault GUIDANCE: escalation=%s source=%s", escalation_id[:8], source)
            return record

    async def update_reprocess_result(
        self, escalation_id: str, result: str, quality_score: float,
        technique_log: Optional[List[Dict]] = None,
        tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._find(escalation_id, "escalation_id", tenant_id)
            if not record:
                return None
            now = datetime.now(timezone.utc).isoformat()
            record["reprocess_result"] = result
            record["reprocess_quality_score"] = round(quality_score, 4)
            record["reprocess_technique_log"] = technique_log or []
            record["reprocess_status"] = REPROCESS_DONE
            record["reprocess_completed_at"] = now
            record["updated_at"] = now
            logger.info("Vault REPROCESS DONE: escalation=%s quality=%.4f",
                         escalation_id[:8], quality_score)
            return record

    async def update_reprocess_status_direct(
        self, escalation_id: str, status: str, tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._find(escalation_id, "escalation_id", tenant_id)
            if not record:
                return None
            record["reprocess_status"] = status
            record["updated_at"] = datetime.now(timezone.utc).isoformat()
            logger.info("Vault REPROCESS STATUS: escalation=%s status=%s", escalation_id[:8], status)
            return record

    async def increment_reprocess_attempts(
        self, escalation_id: str, tenant_id: Optional[str] = None,
    ) -> int:
        """BC-017: Atomically increment reprocess_attempts (InMemory).

        Returns the new counter value. Returns -1 if escalation not found.
        """
        with self._lock:
            record = self._find(escalation_id, "escalation_id", tenant_id)
            if not record:
                return -1
            record["reprocess_attempts"] = (record.get("reprocess_attempts") or 0) + 1
            record["updated_at"] = datetime.now(timezone.utc).isoformat()
            new_count = record["reprocess_attempts"]
            logger.info(
                "Vault REPROCESS ATTEMPTS++: escalation=%s attempts=%d",
                escalation_id[:8], new_count,
            )
            return new_count

    async def update_crm_status(
        self, escalation_id: str, status: str, crm_ticket_id: str = "",
        crm_response: Optional[Dict] = None, tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._find(escalation_id, "escalation_id", tenant_id)
            if not record:
                return None
            now = datetime.now(timezone.utc).isoformat()
            record["crm_status"] = status
            if crm_ticket_id:
                record["crm_ticket_id"] = crm_ticket_id
            record["crm_response"] = crm_response
            record["crm_updated_at"] = now
            record["updated_at"] = now
            logger.info("Vault CRM UPDATE: escalation=%s crm_status=%s", escalation_id[:8], status)
            return record

    async def claim_escalation(
        self, escalation_id: str, agent_id: str, tenant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """BC-016: Atomic claim for the in-memory backend.

        Uses self._lock to ensure only one agent wins the claim even under
        concurrent access. The compare-and-set on human_status is the
        atomic primitive.
        """
        with self._lock:
            record = self._find(escalation_id, "escalation_id", tenant_id)
            if not record:
                return {
                    "success": False,
                    "escalation_id": escalation_id,
                    "claimed_by": None,
                    "reason": "not_found",
                }
            if record["human_status"] != HUMAN_PENDING:
                return {
                    "success": False,
                    "escalation_id": escalation_id,
                    "claimed_by": record.get("claimed_by_agent_id"),
                    "reason": "already_claimed" if record["human_status"] == HUMAN_PROCESSING else "not_pending",
                }
            # Atomic claim: transition pending → processing
            now = datetime.now(timezone.utc).isoformat()
            record["human_status"] = HUMAN_PROCESSING
            record["claimed_by_agent_id"] = agent_id
            record["claimed_at"] = now
            record["updated_at"] = now
            logger.info(
                "Vault CLAIM: escalation=%s agent=%s",
                escalation_id[:8], agent_id,
            )
            return {
                "success": True,
                "escalation_id": escalation_id,
                "claimed_by": agent_id,
                "reason": "claimed",
            }

    async def list_escalations(
        self, tenant_id: str,
        human_status: Optional[str] = None,
        reprocess_status: Optional[str] = None,
        limit: int = 50,
        exclude_processing: bool = True,
    ) -> List[Dict[str, Any]]:
        records = [r for r in self._vault if r["tenant_id"] == tenant_id]
        if human_status:
            records = [r for r in records if r["human_status"] == human_status]
        if reprocess_status:
            records = [r for r in records if r["reprocess_status"] == reprocess_status]
        # BC-016: hide tickets currently being worked by another agent
        if exclude_processing and not human_status:
            records = [r for r in records if r["human_status"] != HUMAN_PROCESSING]
        return sorted(records, key=lambda r: r["created_at"], reverse=True)[:limit]

    async def get_vault_stats(self, tenant_id: str) -> Dict[str, Any]:
        records = [r for r in self._vault if r["tenant_id"] == tenant_id]
        return {
            "tenant_id": tenant_id,
            "total_escalations": len(records),
            "awaiting_human": sum(1 for r in records if r["human_status"] == HUMAN_PENDING),
            "guidance_provided": sum(1 for r in records if r["human_status"] == HUMAN_GUIDANCE_PROVIDED),
            "reprocess_done": sum(1 for r in records if r["reprocess_status"] == REPROCESS_DONE),
            "reprocess_failed": sum(1 for r in records if r["reprocess_status"] == REPROCESS_FAILED),
            "crm_updated": sum(1 for r in records if r["crm_status"] == CRM_UPDATED),
            "crm_pending": sum(1 for r in records if r["crm_status"] == CRM_PENDING),
        }

    async def health_check(self) -> Dict[str, Any]:
        return {
            "backend": "memory",
            "status": "healthy",
            "total_records": len(self._vault),
        }


# ═══════════════════════════════════════════════════════════════
# SUPABASE BACKEND
# ═══════════════════════════════════════════════════════════════

class PostgresVaultDB(VaultStorageBackend):
    """PostgreSQL vault storage using the restricted Jarvis database role."""

    _JSON_TEXT_COLUMNS = frozenset({
        "action_details", "knowledge_context", "crm_data", "customer_context",
        "previous_attempts", "technique_log", "wiki_section_c", "wiki_patterns",
        "escalation_context", "reprocess_technique_log", "crm_response",
    })
    _TIMESTAMP_COLUMNS = frozenset({
        "claimed_at", "created_at", "updated_at", "guidance_timestamp",
        "reprocess_started_at", "reprocess_completed_at", "crm_updated_at",
    })

    @classmethod
    def _serialize(cls, record: Dict[str, Any]) -> Dict[str, Any]:
        """Convert app payload fields to the existing SQL column types."""
        serialized: Dict[str, Any] = {}
        for key, value in record.items():
            if key in cls._JSON_TEXT_COLUMNS and isinstance(value, (dict, list)):
                serialized[key] = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
            elif key in cls._TIMESTAMP_COLUMNS and isinstance(value, str):
                raw = value.strip()
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00")) if raw else None
                if parsed is not None and parsed.tzinfo is not None:
                    parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
                serialized[key] = parsed
            elif key in cls._TIMESTAMP_COLUMNS and isinstance(value, datetime):
                parsed = value
                if parsed.tzinfo is not None:
                    parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
                serialized[key] = parsed
            else:
                serialized[key] = value
        return serialized

    @classmethod
    def _deserialize_record(cls, record: Dict[str, Any]) -> Dict[str, Any]:
        """Restore JSON-text columns and datetime values to API-friendly data."""
        decoded = dict(record)
        for key in cls._JSON_TEXT_COLUMNS:
            value = decoded.get(key)
            if isinstance(value, str):
                try:
                    decoded[key] = json.loads(value)
                except (TypeError, ValueError):
                    pass
        for key in cls._TIMESTAMP_COLUMNS:
            value = decoded.get(key)
            if isinstance(value, datetime):
                decoded[key] = value.isoformat()
        return decoded

    def __init__(self):
        if not JARVIS_DATABASE_URL and IS_PRODUCTION:
            raise RuntimeError("JARVIS_DATABASE_URL is required in production")

    @staticmethod
    def _tenant_from_query(filters: str = "", data: Optional[Dict] = None) -> str:
        from app.core.jarvis_pipeline.jarvis_storage import current_tenant_id, validate_tenant_id
        active_tenant = current_tenant_id()
        requested_tenant = (data or {}).get("tenant_id")
        payload_company = (data or {}).get("company_id")
        if requested_tenant and payload_company and requested_tenant != payload_company:
            raise PermissionError("Conflicting tenant identifiers in vault payload")
        requested_tenant = requested_tenant or payload_company
        for key, value in parse_qsl(filters, keep_blank_values=True):
            if key == "tenant_id" and value.startswith("eq."):
                requested = value[3:]
                if requested_tenant and requested_tenant != requested:
                    raise PermissionError("Conflicting tenant filters")
                requested_tenant = requested
        if active_tenant and requested_tenant and active_tenant != requested_tenant:
            raise PermissionError("Tenant context does not match requested vault tenant")
        return validate_tenant_id(active_tenant or requested_tenant)

    @staticmethod
    def _where(filters: str, params: Dict[str, Any]) -> str:
        allowed = {
            "tenant_id", "escalation_id", "original_ticket_id", "notification_key",
            "escalation_source", "human_status", "reprocess_status", "reprocess_attempts",
            "crm_status", "claimed_by_agent_id", "created_at", "updated_at",
            "human_guidance", "guidance_source", "crm_ticket_id", "crm_provider",
        }
        clauses = []
        for index, (field, expression) in enumerate(parse_qsl(filters, keep_blank_values=True)):
            if field in {"order", "limit", "select"}:
                continue
            if field not in allowed or "." not in expression:
                raise ValueError("Unsupported escalation vault filter")
            operator, value = expression.split(".", 1)
            sql_operator = {"eq": "=", "neq": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}.get(operator)
            if operator == "is" and value == "null":
                clauses.append(f"{field} IS NULL")
                continue
            if not sql_operator:
                raise ValueError("Unsupported escalation vault filter operator")
            name = f"filter_{index}"
            params[name] = value
            clauses.append(f"{field} {sql_operator} :{name}")
        return " AND ".join(clauses) if clauses else "TRUE"

    async def _post(self, path: str, body: Dict) -> Dict:
        if path != TABLE_VAULT:
            raise ValueError("Escalation vault table is not allowlisted")
        tenant = self._tenant_from_query(data=body)
        record = self._serialize(dict(body))
        if isinstance(record.get("payload"), (dict, list)):
            record["payload"] = json.dumps(record["payload"], separators=(",", ":"))
        record["tenant_id"] = tenant
        allowed = {
            "escalation_id", "tenant_id", "original_ticket_id", "notification_key",
            "escalation_source", "payload", "human_status", "reprocess_status",
            "reprocess_attempts", "crm_status", "claimed_by_agent_id", "claimed_at",
            "created_at", "updated_at", "original_query", "ticket_type", "complexity",
            "required_action", "action_details", "knowledge_context", "crm_data",
            "customer_context", "previous_attempts", "failure_analysis", "quality_score",
            "technique_log", "variant_tier", "wiki_section_c", "wiki_patterns",
            "escalation_context", "combined_answer", "formatted_response", "human_guidance",
            "guidance_timestamp", "guidance_source", "reprocess_result",
            "reprocess_quality_score", "reprocess_technique_log", "reprocess_started_at",
            "reprocess_completed_at", "crm_ticket_id", "crm_provider", "crm_updated_at",
            "crm_response",
        }
        record = {key: value for key, value in record.items() if key in allowed}
        if not record.get("escalation_id"):
            record["escalation_id"] = str(uuid.uuid4())
        columns = list(record)
        names = [f"v_{index}" for index in range(len(columns))]
        params = {name: record[column] for name, column in zip(names, columns)}
        sql = (
            f"INSERT INTO public.{TABLE_VAULT} ({', '.join(columns)}) "
            f"VALUES ({', '.join(':' + name for name in names)}) RETURNING *"
        )
        from sqlalchemy import text
        def execute():
            from app.core.jarvis_pipeline.jarvis_storage import tenant_connection
            with tenant_connection(tenant) as connection:
                row = connection.execute(text(sql), params).mappings().one()
                return self._deserialize_record(dict(row))
        return await asyncio.to_thread(execute)

    async def _patch(self, path: str, body: Dict, filters: str = "") -> Dict:
        if path != TABLE_VAULT:
            raise ValueError("Escalation vault table is not allowlisted")
        tenant = self._tenant_from_query(filters)
        allowed = {
            "human_status", "reprocess_status", "reprocess_attempts", "crm_status",
            "claimed_by_agent_id", "claimed_at", "updated_at", "human_guidance",
            "guidance_timestamp", "guidance_source", "reprocess_result",
            "reprocess_quality_score", "reprocess_technique_log", "reprocess_started_at",
            "reprocess_completed_at", "crm_ticket_id", "crm_provider", "crm_updated_at",
            "crm_response",
        }
        update = self._serialize(dict(body))
        if any(key not in allowed for key in update):
            raise ValueError("Unsupported escalation vault update field")
        params: Dict[str, Any] = {"tenant_id": tenant}
        where = self._where(filters, params)
        assignments = []
        for index, (column, value) in enumerate(update.items()):
            name = f"set_{index}"
            assignments.append(f"{column} = :{name}")
            params[name] = value
        if not assignments:
            return {}
        from sqlalchemy import text
        def execute():
            from app.core.jarvis_pipeline.jarvis_storage import tenant_connection
            with tenant_connection(tenant) as connection:
                rows = connection.execute(text(
                    f"UPDATE public.{TABLE_VAULT} SET {', '.join(assignments)} "
                    f"WHERE tenant_id = :tenant_id AND ({where}) RETURNING *"
                ), params).mappings().all()
                return self._deserialize_record(dict(rows[0])) if rows else {}
        return await asyncio.to_thread(execute)

    async def _get(self, path: str, filters: str = "", limit: int = 1) -> List[Dict]:
        if path != TABLE_VAULT:
            raise ValueError("Escalation vault table is not allowlisted")
        tenant = self._tenant_from_query(filters)
        params: Dict[str, Any] = {"tenant_id": tenant, "limit": min(max(int(limit), 1), 1000)}
        where = self._where(filters, params)
        order = next((value for key, value in parse_qsl(filters, keep_blank_values=True) if key == "order"), "created_at.desc")
        order_parts = []
        for item in order.split(","):
            field, _, direction = item.partition(".")
            if field not in {"created_at", "updated_at", "escalation_id", "human_status", "reprocess_status"}:
                raise ValueError("Unsupported escalation vault sort field")
            order_parts.append(f"{field} {'DESC' if direction.lower() == 'desc' else 'ASC'}")
        from sqlalchemy import text
        def execute():
            from app.core.jarvis_pipeline.jarvis_storage import tenant_connection
            with tenant_connection(tenant) as connection:
                rows = connection.execute(text(
                    f"SELECT * FROM public.{TABLE_VAULT} "
                    f"WHERE tenant_id = :tenant_id AND ({where}) "
                    f"ORDER BY {', '.join(order_parts)} LIMIT :limit"
                ), params).mappings().all()
                return [self._deserialize_record(dict(row)) for row in rows]
        return await asyncio.to_thread(execute)

    async def save_escalation(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Persist the same complete record shape as the in-memory backend."""
        now = datetime.now(timezone.utc).isoformat()
        record: Dict[str, Any] = {
            "escalation_id": data.get("escalation_id") or str(uuid.uuid4()),
            "tenant_id": data.get("tenant_id") or "",
            "original_ticket_id": data.get("original_ticket_id", ""),
            "notification_key": data.get("notification_key", ""),
            "escalation_source": data.get("escalation_source", SOURCE_NODE_8),
            "original_query": data.get("original_query", ""),
            "ticket_type": data.get("ticket_type", ""),
            "complexity": data.get("complexity", ""),
            "required_action": data.get("required_action", ""),
            "action_details": data.get("action_details", {}),
            "knowledge_context": data.get("knowledge_context", []),
            "crm_data": data.get("crm_data", {}),
            "customer_context": data.get("customer_context", {}),
            "previous_attempts": data.get("previous_attempts", []),
            "failure_analysis": data.get("failure_analysis", ""),
            "quality_score": data.get("quality_score", 0.0),
            "technique_log": data.get("technique_log", []),
            "variant_tier": data.get("variant_tier", "parwa"),
            "wiki_section_c": data.get("wiki_section_c", []),
            "wiki_patterns": data.get("wiki_patterns", []),
            "escalation_context": data.get("escalation_context", {}),
            "combined_answer": data.get("combined_answer", ""),
            "formatted_response": data.get("formatted_response", ""),
            "human_guidance": data.get("human_guidance", ""),
            "human_status": HUMAN_PENDING,
            "guidance_timestamp": data.get("guidance_timestamp"),
            "guidance_source": data.get("guidance_source"),
            "claimed_by_agent_id": data.get("claimed_by_agent_id"),
            "claimed_at": data.get("claimed_at"),
            "reprocess_status": REPROCESS_PENDING,
            "reprocess_result": data.get("reprocess_result", ""),
            "reprocess_quality_score": data.get("reprocess_quality_score"),
            "reprocess_technique_log": data.get("reprocess_technique_log", []),
            "reprocess_started_at": data.get("reprocess_started_at"),
            "reprocess_completed_at": data.get("reprocess_completed_at"),
            "reprocess_attempts": data.get("reprocess_attempts", 0),
            "crm_ticket_id": data.get("crm_ticket_id", ""),
            "crm_provider": data.get("crm_provider", ""),
            "crm_status": CRM_PENDING,
            "crm_updated_at": data.get("crm_updated_at"),
            "crm_response": data.get("crm_response"),
            "created_at": data.get("created_at") or now,
            "updated_at": data.get("updated_at") or now,
        }
        # Preserve caller-supplied values while guaranteeing mandatory IDs,
        # tenant scope, and state defaults used by the database schema.
        record.update(data)
        record["escalation_id"] = data.get("escalation_id") or str(uuid.uuid4())
        record["tenant_id"] = data.get("tenant_id") or ""
        record["human_status"] = data.get("human_status") or HUMAN_PENDING
        record["reprocess_status"] = data.get("reprocess_status") or REPROCESS_PENDING
        record["reprocess_attempts"] = int(data.get("reprocess_attempts") or 0)
        record["crm_status"] = data.get("crm_status") or CRM_PENDING
        record["created_at"] = data.get("created_at") or now
        record["updated_at"] = data.get("updated_at") or now

        serialized = self._serialize(record)
        saved = await self._post(TABLE_VAULT, serialized)
        logger.info("Vault SAVE (PostgreSQL): escalation=%s", saved.get("escalation_id", "")[:8])
        return saved

    async def get_escalation(self, escalation_id: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        filters = f"escalation_id=eq.{escalation_id}"
        if tenant_id:
            filters += f"&tenant_id=eq.{tenant_id}"
        results = await self._get(TABLE_VAULT, filters, limit=1)
        return results[0] if results else None

    async def get_escalation_by_ticket(self, ticket_id: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        filters = f"original_ticket_id=eq.{ticket_id}"
        if tenant_id:
            filters += f"&tenant_id=eq.{tenant_id}"
        results = await self._get(TABLE_VAULT, filters, limit=1)
        return results[0] if results else None

    async def get_escalation_by_notification(self, notification_key: str, tenant_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        filters = f"notification_key=eq.{notification_key}"
        if tenant_id:
            filters += f"&tenant_id=eq.{tenant_id}"
        results = await self._get(TABLE_VAULT, filters, limit=1)
        return results[0] if results else None

    async def get_pending_resumes(self, tenant_id: str) -> List[Dict[str, Any]]:
        filters = f"tenant_id=eq.{tenant_id}&human_status=eq.{HUMAN_GUIDANCE_PROVIDED}&reprocess_status=eq.{REPROCESS_PENDING}"
        return await self._get(TABLE_VAULT, filters, limit=50)

    async def update_human_guidance(
        self, escalation_id: str, guidance: str, source: str = "jarvis_chat",
        tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        try:
            record = await self._patch(
                TABLE_VAULT,
                {
                    "human_guidance": guidance,
                    "human_status": HUMAN_GUIDANCE_PROVIDED,
                    "guidance_timestamp": now,
                    "guidance_source": source,
                    "updated_at": now,
                },
                filters=(f"escalation_id=eq.{escalation_id}" + (f"&tenant_id=eq.{tenant_id}" if tenant_id else "")),
            )
            logger.info("Vault GUIDANCE (PostgreSQL): escalation=%s", escalation_id[:8])
            return record
        except Exception as e:
            logger.error("Failed to update guidance in PostgreSQL: %s", e)
            return None

    async def update_reprocess_result(
        self, escalation_id: str, result: str, quality_score: float,
        technique_log: Optional[List[Dict]] = None,
        tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        try:
            record = await self._patch(
                TABLE_VAULT,
                {
                    "reprocess_result": result,
                    "reprocess_quality_score": round(quality_score, 4),
                    "reprocess_technique_log": json.dumps(technique_log or []),
                    "reprocess_status": REPROCESS_DONE,
                    "reprocess_completed_at": now,
                    "updated_at": now,
                },
                filters=(f"escalation_id=eq.{escalation_id}" + (f"&tenant_id=eq.{tenant_id}" if tenant_id else "")),
            )
            logger.info("Vault REPROCESS DONE (PostgreSQL): escalation=%s", escalation_id[:8])
            return record
        except Exception as e:
            logger.error("Failed to update reprocess in PostgreSQL: %s", e)
            return None

    async def update_reprocess_status_direct(
        self, escalation_id: str, status: str, tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        try:
            record = await self._patch(
                TABLE_VAULT,
                {"reprocess_status": status, "updated_at": now},
                filters=(f"escalation_id=eq.{escalation_id}" + (f"&tenant_id=eq.{tenant_id}" if tenant_id else "")),
            )
            logger.info("Vault REPROCESS STATUS (PostgreSQL): escalation=%s status=%s", escalation_id[:8], status)
            return record
        except Exception as e:
            logger.error("Failed to update reprocess status in PostgreSQL: %s", e)
            return None

    async def increment_reprocess_attempts(
        self, escalation_id: str, tenant_id: Optional[str] = None,
    ) -> int:
        """Atomically increment attempts under the active tenant's RLS policy."""
        try:
            tenant = self._tenant_from_query(
                f"tenant_id=eq.{tenant_id}" if tenant_id else ""
            )
            from sqlalchemy import text
            def execute():
                from app.core.jarvis_pipeline.jarvis_storage import tenant_connection
                with tenant_connection(tenant) as connection:
                    return connection.execute(text(
                        "UPDATE public.parwa_escalation_vault "
                        "SET reprocess_attempts = COALESCE(reprocess_attempts, 0) + 1, "
                        "updated_at = timezone('utc', now()) "
                        "WHERE tenant_id = :tenant_id AND escalation_id = :escalation_id "
                        "RETURNING reprocess_attempts"
                    ), {"tenant_id": tenant, "escalation_id": escalation_id}).scalar_one_or_none()
            result = await asyncio.to_thread(execute)
            return int(result) if result is not None else -1
        except Exception as exc:
            logger.error("Failed to increment reprocess_attempts in PostgreSQL: %s", type(exc).__name__)
            return -1

    async def update_crm_status(
        self, escalation_id: str, status: str, crm_ticket_id: str = "",
        crm_response: Optional[Dict] = None, tenant_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        update: Dict[str, Any] = {
            "crm_status": status,
            "crm_updated_at": now,
            "updated_at": now,
        }
        if crm_ticket_id:
            update["crm_ticket_id"] = crm_ticket_id
        if crm_response:
            update["crm_response"] = json.dumps(crm_response)
        try:
            record = await self._patch(
                TABLE_VAULT, update,
                filters=(f"escalation_id=eq.{escalation_id}" + (f"&tenant_id=eq.{tenant_id}" if tenant_id else "")),
            )
            logger.info("Vault CRM UPDATE (PostgreSQL): escalation=%s", escalation_id[:8])
            return record
        except Exception as e:
            logger.error("Failed to update CRM status in PostgreSQL: %s", e)
            return None

    async def claim_escalation(
        self, escalation_id: str, agent_id: str, tenant_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Atomically claim one pending escalation inside the tenant's RLS scope.

        PostgreSQL's conditional UPDATE is the compare-and-set: only the first
        agent to change a pending record receives a successful RETURNING row.
        """
        now = datetime.now(timezone.utc).isoformat()
        update = {
            "human_status": HUMAN_PROCESSING,
            "claimed_by_agent_id": agent_id,
            "claimed_at": now,
            "updated_at": now,
        }
        # Atomic CAS: only patches if escalation_id matches AND status is pending
        filters = (
            f"escalation_id=eq.{escalation_id}"
            f"&human_status=eq.{HUMAN_PENDING}"
            + (f"&tenant_id=eq.{tenant_id}" if tenant_id else "")
        )
        try:
            record = await self._patch(TABLE_VAULT, update, filters=filters)
            if record:
                logger.info(
                    "Vault CLAIM (PostgreSQL): escalation=%s agent=%s",
                    escalation_id[:8], agent_id,
                )
                return {
                    "success": True,
                    "escalation_id": escalation_id,
                    "claimed_by": agent_id,
                    "reason": "claimed",
                }
            # No row matched → either not found, or already claimed
            current = await self.get_escalation(escalation_id, tenant_id=tenant_id)
            if not current:
                return {
                    "success": False,
                    "escalation_id": escalation_id,
                    "claimed_by": None,
                    "reason": "not_found",
                }
            return {
                "success": False,
                "escalation_id": escalation_id,
                "claimed_by": current.get("claimed_by_agent_id"),
                "reason": "already_claimed" if current.get("human_status") == HUMAN_PROCESSING else "not_pending",
            }
        except Exception as e:
            logger.error("Failed to claim escalation in PostgreSQL: %s", e)
            return {
                "success": False,
                "escalation_id": escalation_id,
                "claimed_by": None,
                "reason": f"error: {type(e).__name__}",
            }

    async def list_escalations(
        self, tenant_id: str,
        human_status: Optional[str] = None,
        reprocess_status: Optional[str] = None,
        limit: int = 50,
        exclude_processing: bool = True,
    ) -> List[Dict[str, Any]]:
        filters = f"tenant_id=eq.{tenant_id}"
        if human_status:
            filters += f"&human_status=eq.{human_status}"
        if reprocess_status:
            filters += f"&reprocess_status=eq.{reprocess_status}"
        # BC-016: hide tickets being worked by another agent
        if exclude_processing and not human_status:
            filters += f"&human_status=neq.{HUMAN_PROCESSING}"
        return await self._get(TABLE_VAULT, filters, limit=limit)

    async def get_vault_stats(self, tenant_id: str) -> Dict[str, Any]:
        # Tenant-scoped aggregation through the restricted PostgreSQL adapter
        records = await self._get(TABLE_VAULT, f"tenant_id=eq.{tenant_id}", limit=1000)
        return {
            "tenant_id": tenant_id,
            "total_escalations": len(records),
            "awaiting_human": sum(1 for r in records if r.get("human_status") == HUMAN_PENDING),
            "guidance_provided": sum(1 for r in records if r.get("human_status") == HUMAN_GUIDANCE_PROVIDED),
            "reprocess_done": sum(1 for r in records if r.get("reprocess_status") == REPROCESS_DONE),
            "reprocess_failed": sum(1 for r in records if r.get("reprocess_status") == REPROCESS_FAILED),
            "crm_updated": sum(1 for r in records if r.get("crm_status") == CRM_UPDATED),
            "crm_pending": sum(1 for r in records if r.get("crm_status") == CRM_PENDING),
        }

    async def health_check(self) -> Dict[str, Any]:
        try:
            from sqlalchemy import text
            def execute():
                from app.core.jarvis_pipeline.jarvis_storage import restricted_connection
                with restricted_connection() as connection:
                    connection.execute(text("SELECT 1 FROM public.parwa_escalation_vault LIMIT 1"))
            await asyncio.to_thread(execute)
            return {"backend": "postgres", "status": "healthy"}
        except Exception as exc:
            logger.error("Vault PostgreSQL health check failed: %s", type(exc).__name__)
            return {"backend": "postgres", "status": "unhealthy"}





# ═══════════════════════════════════════════════════════════════
# SINGLETON
# ═══════════════════════════════════════════════════════════════

_vault_db_instance: Optional[VaultStorageBackend] = None


def get_vault_db() -> VaultStorageBackend:
    """Return restricted PostgreSQL storage, or memory only outside production."""
    global _vault_db_instance
    if _vault_db_instance is None:
        if JARVIS_DATABASE_URL:
            logger.info("Vault DB: Using restricted PostgreSQL backend")
            _vault_db_instance = PostgresVaultDB()
        elif IS_PRODUCTION:
            raise RuntimeError(
                "Production escalation vault requires JARVIS_DATABASE_URL; "
                "refusing in-memory fallback."
            )
        else:
            logger.info("Vault DB: Using InMemory backend (non-production only)")
            _vault_db_instance = InMemoryVaultDB()
    return _vault_db_instance

def reset_vault_db():
    """Reset vault DB singleton (for testing)."""
    global _vault_db_instance
    _vault_db_instance = None
