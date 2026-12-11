"""Normalize CRM Analyser requirements and reconcile them with PARWA-owned evidence."""
from __future__ import annotations
import json
import re
from typing import Any

ANSWER_STATUSES = {"already_provided_elsewhere", "available_not_connected", "not_sure", "not_available", "other"}
EVIDENCE_CLASSES = {"observed", "inferred", "recommended", "unknown", "customer_input_required"}


def _text(value: Any, limit: int = 500) -> str:
    if not isinstance(value, (str, int, float)):
        return ""
    return str(value).strip()[:limit]


def _name_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _text(value, 160).lower()).strip("_")


def _provider_key(value: Any) -> str:
    key = _name_key(value)
    aliases = {
        "google_mail": "gmail",
        "google_workspace_mail": "gmail",
        "postgresql": "postgres",
        "postgres_db": "postgres",
        "mongo_db": "mongodb",
    }
    return aliases.get(key, key)


def _database_type_key(value: Any) -> str:
    key = _name_key(value)
    aliases = {
        "postgresql": "postgres",
        "postgres_db": "postgres",
        "postgresql_db": "postgres",
        "mariadb": "mysql",
        "mongo": "mongodb",
        "mongo_db": "mongodb",
        "sql_server": "mssql",
        "sqlserver": "mssql",
        "microsoft_sql_server": "mssql",
    }
    return aliases.get(key, key)


def _strings(value: Any, limit: int = 20) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("name") or item.get("key") or item.get("id") or item.get("ticket_id") or item.get("reference")
        text = _text(item, 160)
        if text and text not in result:
            result.append(text)
        if len(result) >= limit:
            break
    return result


def _field_names(value: Any) -> list[str]:
    if isinstance(value, (str, dict)):
        value = [value]
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("name") or item.get("field") or item.get("field_name") or item.get("column") or item.get("column_name") or item.get("key")
        name = _text(item, 120)
        if name and name not in result:
            result.append(name)
    return result[:60]


def _safe_systems(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    result = []
    for system in value[:12]:
        if isinstance(system, str):
            key = _name_key(system)
            if key:
                result.append({"key": key, "name": key.replace("_", " ").title(), "category": "custom"})
            continue
        if not isinstance(system, dict):
            continue
        key = _name_key(system.get("key") or system.get("integration_key") or system.get("system_id") or system.get("name"))
        name = _text(system.get("name") or key, 120)
        if key and name:
            result.append({
                "key": key,
                "name": name,
                "category": _text(system.get("category") or "custom", 60),
                "source_kind": _text(system.get("source_kind") or system.get("kind"), 60),
            })
    return result


def _schema_contains_entities(schema: Any, entities: list[str]) -> bool:
    if isinstance(schema, str):
        try:
            schema = json.loads(schema)
        except (TypeError, json.JSONDecodeError):
            return False
    if not isinstance(schema, (dict, list)):
        return False
    haystack = json.dumps(schema, sort_keys=True).lower()
    return all(re.search(r"(?<![a-z0-9])" + re.escape(_text(entity, 120).lower()) + r"(?![a-z0-9])", haystack) for entity in entities)


def _schema_field_names(schema: Any) -> set[str]:
    if isinstance(schema, str):
        try:
            schema = json.loads(schema)
        except (TypeError, json.JSONDecodeError):
            return set()
    found: set[str] = set()

    def visit(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            for key in ("columns", "fields", "properties", "attributes"):
                value = node.get(key)
                if isinstance(value, dict):
                    found.update(_name_key(name) for name in value if _name_key(name))
                    for child in value.values():
                        if isinstance(child, (dict, list)):
                            visit(child)
                elif isinstance(value, list):
                    for item in value:
                        if isinstance(item, str):
                            if _name_key(item):
                                found.add(_name_key(item))
                        elif isinstance(item, dict):
                            name = item.get("name") or item.get("column_name") or item.get("field_name") or item.get("field") or item.get("key")
                            if _name_key(name):
                                found.add(_name_key(name))
                            visit(item)
            for key, child in node.items():
                if key not in {"columns", "fields", "properties", "attributes"} and isinstance(child, (dict, list)):
                    visit(child)
    visit(schema)
    return found


def _schema_contains_fields(schema: Any, fields: list[str]) -> bool:
    available = _schema_field_names(schema)
    return bool(fields) and all(_name_key(field) in available for field in fields)


def is_integration_verified(integration: Any) -> bool:
    """Accept verified rows or legacy active rows with recorded successful health-check evidence."""
    if not integration:
        return False
    if isinstance(integration, dict):
        status = _text(integration.get("status")).lower()
        settings = integration.get("settings")
    else:
        status = _text(getattr(integration, "status", "")).lower()
        settings = getattr(integration, "settings", None)
    if status == "verified":
        return True
    if status != "active":
        return False
    if isinstance(settings, str):
        try:
            settings = json.loads(settings)
        except (TypeError, json.JSONDecodeError):
            settings = {}
    if not isinstance(settings, dict):
        return False
    health = settings.get("health_check")
    return bool(isinstance(health, dict) and health.get("success") is True and _text(health.get("tested_at"), 80))


def integration_connection_state(integration: Any) -> str:
    if is_integration_verified(integration):
        return "verified"
    status = _text(getattr(integration, "status", "")).lower()
    if status in {"active", "connected"}:
        return "unverified"
    if status in {"pending", "pending_oauth", "schema_pending"}:
        return "pending"
    if status in {"error", "revocation_failed"}:
        return "error"
    if status in {"disconnected", "disconnect_pending"}:
        return "disconnected"
    return "not_connected"


def normalize_requirements(
    payload: Any,
    *,
    allow_linked_documents: bool = False,
) -> list[dict[str, Any]]:
    """Normalize Analyser data; only PARWA-owned persisted records may retain document links."""
    containers = []
    if isinstance(payload, dict):
        containers.append(payload)
        for key in ("work_order", "analysis", "result", "data_inventory", "company_analysis"):
            nested = payload.get(key)
            if isinstance(nested, dict):
                containers.append(nested)
                for child_key in ("work_order", "analysis", "result", "data_inventory"):
                    child = nested.get(child_key)
                    if isinstance(child, dict):
                        containers.append(child)
    raw_items = []
    requirement_keys = (
        "data_requirements", "information_requirements", "required_information",
        "data_needs", "requirements", "information_needed",
        "database_requirements", "knowledge_requirements", "knowledge_gaps",
        "document_requirements", "policy_requirements", "policy_gaps",
    )
    for container in containers:
        for key in requirement_keys:
            value = container.get(key)
            if isinstance(value, list):
                kind = (
                    "database" if key == "database_requirements"
                    else "knowledge" if key in {
                        "knowledge_requirements", "knowledge_gaps",
                        "document_requirements", "policy_requirements", "policy_gaps",
                    }
                    else "data"
                )
                raw_items.extend((entry, kind) for entry in value)
    if isinstance(payload, list):
        raw_items = [(entry, "data") for entry in payload]

    result, seen = [], set()
    for index, (item, requirement_kind) in enumerate(raw_items):
        if not isinstance(item, dict):
            continue
        title = _text(
            item.get("title") or item.get("name") or item.get("requirement")
            or item.get("db_key") or item.get("policy_name") or item.get("document_type")
            or item.get("gap"),
            160,
        )
        description = _text(
            item.get("description") or item.get("details") or item.get("purpose")
            or item.get("what_is_needed") or item.get("what_is_missing"),
            600,
        )
        if not title and not description:
            continue
        requirement_id = _text(item.get("id") or item.get("requirement_id"), 100) or re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80] or f"requirement-{index + 1}"
        if requirement_id in seen:
            continue
        seen.add(requirement_id)

        suggested = _safe_systems(
            item.get("suggested_systems") or item.get("potential_sources")
            or item.get("source_options") or item.get("systems") or item.get("platforms")
        )
        integration_keys = _strings(
            item.get("integration_keys") or item.get("suggested_integrations")
            or item.get("source_systems") or item.get("integrations")
            or item.get("required_integrations"),
            20,
        )
        integration_keys.extend(system["key"] for system in suggested if system["key"] not in integration_keys)

        response = item.get("customer_response")
        safe_response = {}
        if isinstance(response, dict) and response.get("status") in ANSWER_STATUSES:
            safe_response = {"status": response["status"], "source_system": _text(response.get("source_system"), 160), "notes": _text(response.get("notes"), 1000)}

        evidence_classification = _text(item.get("evidence_classification") or item.get("evidence_status") or item.get("classification"), 40).lower()
        if evidence_classification not in EVIDENCE_CLASSES:
            evidence_classification = "unknown"
        access_mode = _text(item.get("access_mode") or item.get("access_requirement") or item.get("access"), 30).lower().replace("-", "_")
        access_mode = {"read_only": "read", "write_only": "write", "read_write": "both", "read_and_write": "both"}.get(access_mode, access_mode)
        if access_mode not in {"read", "write", "both", "unknown"}:
            access_mode = "unknown"

        result.append({
            "id": requirement_id,
            "title": title or description[:160],
            "description": description,
            "why_needed": _text(
                item.get("why_needed") or item.get("reason") or item.get("business_impact"),
                500,
            ),
            "category": _text(item.get("category") or ("database" if requirement_kind == "database" else "knowledge" if requirement_kind == "knowledge" else "general"), 80),
            "requirement_kind": _text(item.get("requirement_kind") or requirement_kind, 40),
            "source_kind": _text(item.get("source_kind") or item.get("source_type") or ("database" if requirement_kind == "database" else "document" if requirement_kind == "knowledge" else "unknown"), 60),
            "database_key": _text(item.get("db_key") or item.get("database_key"), 100),
            "database_type": _text(item.get("suggested_type") or item.get("database_type") or item.get("db_type"), 60).lower(),
            "related_ticket_types": _strings(item.get("related_ticket_types") or item.get("ticket_themes") or item.get("ticket_categories"), 20),
            "alternatives": _strings(item.get("alternatives") or item.get("alternative_sources"), 20),
            "priority": _text(item.get("priority") or "medium", 30).lower(),
            "confidence": _text(item.get("confidence") or "unknown", 30).lower(),
            "evidence_classification": evidence_classification,
            "evidence": _strings(
                item.get("evidence") or item.get("supporting_evidence") or item.get("signals"),
                12,
            ),
            "evidence_references": _strings(item.get("evidence_references") or item.get("source_references") or item.get("ticket_ids") or item.get("evidence_refs"), 30),
            "suggested_systems": suggested,
            "integration_keys": integration_keys,
            "data_entities": _strings(
                item.get("data_entities") or item.get("entities")
                or item.get("required_entities") or item.get("required_data"),
                30,
            ),
            "required_fields": _field_names(item.get("required_fields") or item.get("data_fields") or item.get("fields") or item.get("required_attributes")),
            "access_mode": access_mode,
            "data_freshness": _text(item.get("data_freshness") or item.get("freshness_requirement") or item.get("freshness"), 80).lower() or "unknown",
            "dependencies": _strings(item.get("dependencies") or item.get("depends_on"), 20),
            "limitations": _strings(item.get("limitations") or item.get("analysis_limitations"), 12),
            "linked_document_ids": (
                _strings(item.get("linked_document_ids"), 20)
                if allow_linked_documents else []
            ),
            "customer_response": safe_response,
        })
    return result[:100]


def _schema_objects(schema: Any) -> list[dict[str, Any]]:
    if isinstance(schema, str):
        try:
            schema = json.loads(schema)
        except (TypeError, json.JSONDecodeError):
            return []
    if not isinstance(schema, dict):
        return []

    objects: list[dict[str, Any]] = []

    def visit(node: Any) -> None:
        if not isinstance(node, dict):
            return
        for key in ("tables", "collections"):
            entries = node.get(key)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, str):
                        objects.append({"name": entry})
                    elif isinstance(entry, dict):
                        objects.append(entry)
        nested = node.get("schemas")
        if isinstance(nested, list):
            for entry in nested:
                visit(entry)

    visit(schema)
    return objects


def _entity_object_matches(object_name: Any, entity: str) -> bool:
    object_key = _name_key(object_name)
    entity_key = _name_key(entity)
    return bool(
        object_key and entity_key
        and (object_key == entity_key or object_key.endswith("_" + entity_key))
    )


def _schema_requirement_flags(
    schema: Any,
    entities: list[str],
    fields: list[str],
) -> tuple[bool, bool]:
    """Check entities and fields within the same verified schema.

    When entities are specified, required fields must belong to those entity
    objects, not an unrelated table in the same database. This avoids a false
    satisfied result from combining evidence across tables or connections.
    """
    objects = _schema_objects(schema)
    if not objects:
        return False, False

    matching_objects = [
        obj for obj in objects
        if any(_entity_object_matches(obj.get("name") or obj.get("table_name") or obj.get("collection_name"), entity) for entity in entities)
    ] if entities else objects

    entity_ok = not entities or all(
        any(
            _entity_object_matches(
                obj.get("name") or obj.get("table_name") or obj.get("collection_name"),
                entity,
            )
            for obj in objects
        )
        for entity in entities
    )
    field_objects = matching_objects if entities else objects
    def object_field_names(obj: dict[str, Any]) -> set[str]:
        columns = obj.get("columns") or obj.get("fields") or []
        names = columns.keys() if isinstance(columns, dict) else _field_names(columns)
        return {_name_key(name) for name in names if _name_key(name)}

    # A field-only requirement is satisfied only when all requested fields
    # coexist on one entity; finding them scattered across unrelated tables
    # is not enough to prove PARWA can answer the customer's question.
    field_ok = not fields or any(
        all(_name_key(field) in object_field_names(obj) for field in fields)
        for obj in field_objects
    )
    return entity_ok, field_ok


def enrich_requirements(requirements: list[dict[str, Any]], integrations: list[Any], database_connections: list[Any]) -> list[dict[str, Any]]:
    """Compute connection evidence from this tenant's own verified provider/schema records."""
    verified_keys = {_provider_key(getattr(row, "integration_type", "")) for row in integrations if is_integration_verified(row) and getattr(row, "integration_type", None)}
    unverified_keys = {_provider_key(getattr(row, "integration_type", "")) for row in integrations if integration_connection_state(row) == "unverified" and getattr(row, "integration_type", None)}
    pending_keys = {_provider_key(getattr(row, "integration_type", "")) for row in integrations if integration_connection_state(row) == "pending" and getattr(row, "integration_type", None)}
    error_keys = {_provider_key(getattr(row, "integration_type", "")) for row in integrations if integration_connection_state(row) == "error" and getattr(row, "integration_type", None)}
    verified_database_connections = [
        row for row in database_connections
        if getattr(row, "status", None) == "verified" and getattr(row, "schema_analysis", None)
    ]

    enriched = []
    for original in requirements:
        item = dict(original)
        requested_database_type = _database_type_key(item.get("database_type"))
        matching_database_connections = [
            row for row in verified_database_connections
            if not requested_database_type
            or _database_type_key(getattr(row, "db_type", "")) == requested_database_type
        ]
        schemas = [getattr(row, "schema_analysis", None) for row in matching_database_connections]
        customer_status = (item.get("customer_response") or {}).get("status")
        candidates = {_provider_key(key) for key in (item.get("integration_keys") or []) if _provider_key(key)}
        candidates.update(_provider_key(system.get("key")) for system in (item.get("suggested_systems") or []) if isinstance(system, dict) and _provider_key(system.get("key")))
        entities, fields = item.get("data_entities") or [], item.get("required_fields") or []
        access_mode = item.get("access_mode") or "unknown"
        knowledge_requirement = (
            item.get("requirement_kind") in {"knowledge", "document", "policy"}
            or item.get("source_kind") in {"knowledge", "document", "policy"}
        )

        schema_flags = [_schema_requirement_flags(schema, entities, fields) for schema in schemas]
        entity_match = bool(entities) and any(entity_ok for entity_ok, _ in schema_flags)
        field_match = bool(fields) and any(
            entity_ok and field_ok if entities else field_ok
            for entity_ok, field_ok in schema_flags
        )
        structural_match = bool(entities or fields) and any(
            entity_ok and field_ok for entity_ok, field_ok in schema_flags
        )
        # A schema proves structure, not write permissions or freshness.
        # Write/read-write and near-real-time requirements need operation/data
        # freshness evidence before PARWA can mark them satisfied.
        freshness = _text(item.get("data_freshness"), 80).lower()
        freshness_required = freshness not in {
            "", "unknown", "unspecified", "not_specified", "none", "n/a",
        }
        schema_match = (
            structural_match
            and not knowledge_requirement
            and access_mode not in {"write", "both"}
            and not freshness_required
        )

        provider_match = bool(candidates & verified_keys)
        exact_capability_requested = bool(entities or fields) or access_mode in {"write", "both"}
        # A connected provider does not prove that a required policy or
        # knowledge document exists or contains the required information.
        integration_match = provider_match and not exact_capability_requested and not knowledge_requirement
        verified = integration_match or schema_match

        if verified:
            item["status"] = "already_connected"
            item["connection_state"] = "verified" if integration_match else "schema_discovered"
            item["connection_evidence"] = "verified_integration" if integration_match else "schema_discovered"
        else:
            item["status"] = customer_status if customer_status in ANSWER_STATUSES else "not_sure"
            if knowledge_requirement and item.get("linked_document_ids"):
                item["connection_state"] = "knowledge_documents_linked_unverified"
            elif knowledge_requirement and provider_match:
                item["connection_state"] = "provider_verified_knowledge_unconfirmed"
            elif provider_match and access_mode in {"write", "both"}:
                item["connection_state"] = "provider_verified_permissions_unconfirmed"
            elif provider_match and exact_capability_requested:
                item["connection_state"] = "provider_verified_data_unconfirmed"
            elif candidates & unverified_keys:
                item["connection_state"] = "unverified"
            elif candidates & pending_keys:
                item["connection_state"] = "pending"
            elif candidates & error_keys:
                item["connection_state"] = "error"
            elif structural_match and freshness_required:
                item["connection_state"] = "schema_discovered_freshness_unconfirmed"
            elif entity_match or field_match:
                item["connection_state"] = "partial_schema"
            else:
                item["connection_state"] = "not_connected"
            item["connection_evidence"] = None

        item["connection_verified_by_parwa"] = bool(verified)
        item["data_entities_verified"] = entity_match if entities else None
        item["data_fields_verified"] = field_match if fields else None
        enriched.append(item)
    return enriched
