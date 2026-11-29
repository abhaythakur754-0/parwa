"""Privacy-preserving database schema metadata normalization."""

import hashlib
import json
import re
from typing import Any, Dict, Iterable


def sanitize_schema_metadata(schema: Any) -> Dict[str, Any]:
    """Retain structural schema information while excluding row/sample values."""
    if isinstance(schema, str):
        try:
            import json
            schema = json.loads(schema)
        except (TypeError, ValueError):
            return {}
    if not isinstance(schema, dict):
        return {}

    safe: Dict[str, Any] = {}
    for key in ("summary", "database_type", "db_type", "analyzed_at", "source"):
        value = schema.get(key)
        if isinstance(value, (str, int, float, bool)):
            safe[key] = str(value)[:500] if isinstance(value, str) else value

    for collection_key in ("tables", "collections", "schemas"):
        items = schema.get(collection_key)
        if not isinstance(items, list):
            continue
        safe_items = []
        for item in items[:100]:
            if isinstance(item, str):
                safe_items.append({"name": item[:200]})
                continue
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("table_name") or item.get("collection_name")
            entry: Dict[str, Any] = {"name": str(name or "unknown")[:200]}
            schema_name = item.get("schema") or item.get("schema_name")
            if isinstance(schema_name, str):
                entry["schema"] = schema_name[:200]
            table_type = item.get("type") or item.get("table_type")
            if isinstance(table_type, str):
                entry["type"] = table_type[:100]
            columns = item.get("columns") or item.get("fields")
            if isinstance(columns, list):
                entry["columns"] = []
                for column in columns[:100]:
                    if isinstance(column, str):
                        entry["columns"].append({"name": column[:200]})
                    elif isinstance(column, dict):
                        col_name = column.get("name") or column.get("column_name") or column.get("field")
                        col_type = column.get("type") or column.get("data_type")
                        col = {
                            "name": str(col_name or "unknown")[:200],
                            "type": str(col_type or "unknown")[:100],
                        }
                        for flag in ("nullable", "primary_key", "is_primary_key", "foreign_key"):
                            flag_value = column.get(flag)
                            if isinstance(flag_value, (bool, str, int)):
                                col[flag] = flag_value
                        entry["columns"].append(col)
            safe_items.append(entry)
        safe[collection_key] = safe_items

    relationships = schema.get("relationships")
    if isinstance(relationships, list):
        safe["relationships"] = []
        for relationship in relationships[:200]:
            if not isinstance(relationship, dict):
                continue
            safe["relationships"].append({
                key: str(relationship.get(key))[:200]
                for key in (
                    "source_table", "source_column",
                    "target_table", "target_column", "type",
                )
                if relationship.get(key) is not None
            })
    return safe



def schema_fingerprint(schema: Dict[str, Any]) -> str:
    """Hash structural metadata only; timestamps and summaries do not version a schema."""
    structural = {
        key: schema.get(key)
        for key in ("database_type", "db_type", "tables", "collections", "schemas", "relationships")
        if key in schema
    }
    payload = json.dumps(structural, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_ENTITY_ALIASES = {
    "customers": {"customer", "customers", "contact", "contacts", "client", "clients", "account", "accounts"},
    "tickets": {"ticket", "tickets", "case", "cases", "conversation", "conversations"},
    "orders": {"order", "orders", "purchase", "purchases"},
    "payments": {"payment", "payments", "transaction", "transactions", "invoice", "invoices"},
    "products": {"product", "products", "item", "items", "inventory", "inventories"},
}


def build_business_data_map(connections: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Build a privacy-safe map from discovered structure; never guess source of truth."""
    entities: Dict[str, Dict[str, Any]] = {
        key: {"source_of_truth": None, "source_of_truth_status": "unassigned", "sources": []}
        for key in _ENTITY_ALIASES
    }
    unmapped = []
    for connection in connections:
        schema = connection.get("schema_analysis") or {}
        if isinstance(schema, str):
            try:
                schema = json.loads(schema)
            except (TypeError, ValueError):
                schema = {}
        if not isinstance(schema, dict):
            continue
        for collection_key in ("tables", "collections"):
            for item in schema.get(collection_key, []) if isinstance(schema.get(collection_key), list) else []:
                if isinstance(item, str):
                    item = {"name": item}
                if not isinstance(item, dict):
                    continue
                object_name = str(item.get("name") or "unknown")[:200]
                normalized = re.sub(r"[^a-z0-9]+", "_", object_name.lower()).strip("_")
                category = next((key for key, aliases in _ENTITY_ALIASES.items()
                                 if normalized in aliases or normalized.rstrip("s") in aliases), None)
                source = {
                    "connection_id": str(connection.get("id") or ""),
                    "connection_name": str(connection.get("name") or "")[:255],
                    "integration_type": str(connection.get("integration_type") or "")[:100],
                    "object_name": object_name,
                    "fields": [
                        {"name": str(col.get("name") or "")[:200], "type": str(col.get("type") or "unknown")[:100]}
                        for col in (item.get("columns") or item.get("fields") or [])
                        if isinstance(col, dict)
                    ][:100],
                    "schema_version": schema.get("schema_version"),
                    "schema_hash": schema.get("schema_hash"),
                }
                if category:
                    entities[category]["sources"].append(source)
                else:
                    unmapped.append(source)
    return {
        "entities": entities,
        "unmapped_objects": unmapped,
        "source_of_truth_policy": "Unassigned until explicitly verified by the tenant; discovery alone does not establish authority.",
    }
