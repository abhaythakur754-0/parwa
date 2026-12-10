"""Normalize Analyzer requirements and reconcile tenant-owned PARWA evidence."""
from __future__ import annotations
import json
import re
from typing import Any
ANSWER_STATUSES = {"already_provided_elsewhere", "available_not_connected", "not_sure", "not_available", "other"}
def _text(value: Any, limit: int = 500) -> str:
    return str(value).strip()[:limit] if isinstance(value, (str, int, float)) else ""
def _strings(values: Any, limit: int = 20) -> list[str]:
    if not isinstance(values, list):
        values = [values] if isinstance(values, str) else []
    result = []
    for value in values[:limit]:
        if isinstance(value, dict):
            value = value.get("name") or value.get("label") or value.get("entity")
        item = _text(value, 120)
        if item and item.lower() not in {entry.lower() for entry in result}:
            result.append(item)
    return result
def _provider_key(value: Any) -> str:
    value = re.sub(r"[^a-z0-9]+", "_", _text(value, 120).lower()).strip("_")
    return {"google_mail": "gmail", "postgresql": "postgres"}.get(value, value)
def normalize_requirements(payload: Any) -> list[dict[str, Any]]:
    """Accept supported Analyzer naming variants and retain allowlisted fields only."""
    if isinstance(payload, dict):
        for key in ("data_requirements", "information_requirements", "required_information", "data_needs", "requirements"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
        else:
            return []
    if not isinstance(payload, list):
        return []
    normalized, seen = [], set()
    for index, item in enumerate(payload[:100]):
        if isinstance(item, str):
            item = {"title": item}
        if not isinstance(item, dict):
            continue
        title = _text(item.get("title") or item.get("name") or item.get("requirement") or item.get("label"), 180)
        if not title:
            continue
        raw_id = _text(item.get("id") or item.get("requirement_id"), 100)
        requirement_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_id or title.lower()).strip("-")[:100] or f"requirement-{index + 1}"
        if requirement_id in seen:
            requirement_id = f"{requirement_id}-{index + 1}"
        seen.add(requirement_id)
        systems = item.get("suggested_systems") or item.get("suggested_sources") or item.get("platforms") or item.get("systems") or []
        if not isinstance(systems, list):
            systems = [systems]
        safe_systems = []
        for system in systems[:20]:
            if isinstance(system, str):
                system = {"name": system}
            if not isinstance(system, dict):
                continue
            name = _text(system.get("name") or system.get("label") or system.get("system"), 120)
            key = _provider_key(system.get("key") or system.get("integration_key") or system.get("system_id") or name)
            if name or key:
                safe_systems.append({"key": key, "name": name or key, "category": _text(system.get("category"), 60)})
        response = item.get("customer_response")
        if not isinstance(response, dict) or response.get("status") not in ANSWER_STATUSES:
            response = {}
        else:
            response = {"status": response["status"], "source_system": _text(response.get("source_system"), 160), "notes": _text(response.get("notes"), 1000)}
        normalized.append({
            "id": requirement_id, "title": title,
            "description": _text(item.get("description") or item.get("purpose") or item.get("what_is_needed"), 1000),
            "why_needed": _text(item.get("why_needed") or item.get("business_impact") or item.get("reason"), 1000),
            "category": _text(item.get("category"), 80),
            "priority": _text(item.get("priority") or "medium", 20).lower(),
            "confidence": _text(item.get("confidence"), 40),
            "evidence": _strings(item.get("evidence") or item.get("signals") or [], 10),
            "suggested_systems": safe_systems,
            "data_entities": _strings(item.get("data_entities") or item.get("required_data") or item.get("entities") or [], 20),
            "customer_response": response,
        })
    return normalized
def _schema_contains_entities(schema_value: Any, entities: list[str]) -> bool:
    if not entities:
        return False
    if isinstance(schema_value, str):
        try:
            schema_value = json.loads(schema_value)
        except (TypeError, ValueError):
            return False
    if not isinstance(schema_value, dict):
        return False
    structure = json.dumps(schema_value, ensure_ascii=True).lower()
    return any(re.search(r"\b" + re.escape(entity.lower()) + r"\b", structure) for entity in entities)
def enrich_requirements(requirements: list[dict[str, Any]], integrations: list[Any], database_connections: list[Any]) -> list[dict[str, Any]]:
    """Only successful tenant-owned tests/schema discovery can set connected."""
    verified_keys = {
        _provider_key(getattr(row, "integration_type", ""))
        for row in integrations if getattr(row, "status", "") == "verified"
    }
    unverified_keys = {
        _provider_key(getattr(row, "integration_type", ""))
        for row in integrations if getattr(row, "status", "") in {"active", "connected"}
    }
    verified_schemas = [row for row in database_connections if getattr(row, "status", "") == "verified"]
    result = []
    for original in requirements:
        requirement = dict(original)
        candidate_keys = {
            _provider_key(system.get("key") or system.get("name"))
            for system in requirement.get("suggested_systems", []) if isinstance(system, dict)
        }
        candidate_keys.update(_provider_key(key) for key in requirement.get("integration_keys", []) if isinstance(key, str))
        entity_match = any(
            _schema_contains_entities(getattr(connection, "schema_analysis", None), requirement.get("data_entities") or [])
            for connection in verified_schemas
        )
        verified = bool(candidate_keys & verified_keys) or entity_match
        unverified = not verified and bool(candidate_keys & unverified_keys)
        response = requirement.get("customer_response") or {}
        requirement["status"] = "already_connected" if verified else response.get("status", "not_sure")
        requirement["connection_state"] = "verified" if verified else "unverified" if unverified else "not_connected"
        requirement["connection_verified_by_parwa"] = verified
        requirement["customer_response"] = response
        result.append(requirement)
    return result
