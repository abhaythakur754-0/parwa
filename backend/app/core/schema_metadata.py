"""Privacy-preserving database schema metadata normalization."""

import hashlib
import json
import re
from typing import Any, Dict, Iterable, Iterator, Optional, Tuple


def _safe_name(value: Any, limit: int = 200) -> str:
    return str(value or "unknown")[:limit]


def _sanitize_relationships(relationships: Any) -> list:
    if not isinstance(relationships, list):
        return []
    aliases = {
        "source_table": ("source_table", "from_table"),
        "source_column": ("source_column", "from_column"),
        "target_table": ("target_table", "to_table", "referenced_table"),
        "target_column": ("target_column", "to_column", "referenced_column"),
        "type": ("type", "relationship_type", "constraint_type"),
    }
    safe_relationships = []
    for relationship in relationships[:200]:
        if not isinstance(relationship, dict):
            continue
        safe = {}
        for target, candidates in aliases.items():
            value = next((relationship[key] for key in candidates if relationship.get(key) is not None), None)
            if value is not None:
                safe[target] = str(value)[:200]
        if safe:
            safe_relationships.append(safe)
    return safe_relationships


def _sanitize_schema_object(item: Any) -> Optional[Dict[str, Any]]:
    """Keep object/field structure and discard descriptions, examples and row data."""
    if isinstance(item, str):
        return {"name": item[:200]}
    if not isinstance(item, dict):
        return None

    name = item.get("name") or item.get("table_name") or item.get("collection_name")
    entry: Dict[str, Any] = {"name": _safe_name(name)}
    schema_name = item.get("schema") or item.get("schema_name")
    if isinstance(schema_name, str):
        entry["schema"] = schema_name[:200]
    object_type = item.get("type") or item.get("table_type")
    if isinstance(object_type, str):
        entry["type"] = object_type[:100]

    columns = item.get("columns") or item.get("fields")
    if isinstance(columns, list):
        entry["columns"] = []
        for column in columns[:100]:
            if isinstance(column, str):
                entry["columns"].append({"name": column[:200], "type": "unknown"})
                continue
            if not isinstance(column, dict):
                continue
            col_name = column.get("name") or column.get("column_name") or column.get("field")
            col_type = column.get("type") or column.get("data_type")
            col: Dict[str, Any] = {"name": _safe_name(col_name), "type": _safe_name(col_type, 100)}
            for flag in ("nullable", "primary_key", "is_primary_key", "foreign_key", "is_foreign_key"):
                flag_value = column.get(flag)
                if isinstance(flag_value, (bool, str, int)):
                    col[flag] = flag_value
            entry["columns"].append(col)

    nested_relationships = _sanitize_relationships(item.get("relationships"))
    if nested_relationships:
        entry["relationships"] = nested_relationships
    for nested_key in ("tables", "collections", "schemas"):
        nested_items = item.get(nested_key)
        if isinstance(nested_items, list):
            entry[nested_key] = [
                safe_item
                for nested_item in nested_items[:100]
                if (safe_item := _sanitize_schema_object(nested_item)) is not None
            ]
    return entry


def sanitize_schema_metadata(schema: Any) -> Dict[str, Any]:
    """Retain allowlisted structural metadata; never persist free-form or row values."""
    if isinstance(schema, str):
        try:
            schema = json.loads(schema)
        except (TypeError, ValueError):
            return {}
    if not isinstance(schema, dict):
        return {}

    safe: Dict[str, Any] = {}
    for key in ("database_type", "db_type", "analyzed_at", "schema_changed_at", "source", "schema_hash"):
        value = schema.get(key)
        if isinstance(value, (str, int, float, bool)):
            safe[key] = str(value)[:500] if isinstance(value, str) else value
    version = schema.get("schema_version")
    if isinstance(version, int) and not isinstance(version, bool):
        safe["schema_version"] = version
    for collection_key in ("tables", "collections", "schemas"):
        items = schema.get(collection_key)
        if isinstance(items, list):
            safe[collection_key] = [
                safe_item
                for item in items[:100]
                if (safe_item := _sanitize_schema_object(item)) is not None
            ]
    relationships = _sanitize_relationships(schema.get("relationships"))
    if relationships:
        safe["relationships"] = relationships
    return safe


def schema_fingerprint(schema: Dict[str, Any]) -> str:
    """Hash structural metadata only; timestamps, summaries and values are excluded."""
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


def _iter_schema_objects(schema: Dict[str, Any]) -> Iterator[Tuple[str, Dict[str, Any], Optional[str]]]:
    """Yield tables/collections, including objects nested under named schemas."""
    def visit(node: Dict[str, Any], schema_name: Optional[str] = None) -> Iterator[Tuple[str, Dict[str, Any], Optional[str]]]:
        for object_type in ("tables", "collections"):
            items = node.get(object_type)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, str):
                        item = {"name": item}
                    if isinstance(item, dict):
                        yield object_type, item, schema_name or item.get("schema")
        nested_schemas = node.get("schemas")
        if isinstance(nested_schemas, list):
            for nested in nested_schemas:
                if isinstance(nested, dict):
                    nested_name = str(nested.get("name") or schema_name or "")[:200] or None
                    yield from visit(nested, nested_name)
    yield from visit(schema)


def has_discovered_schema_objects(schema: Any) -> bool:
    """Return true only when discovery contains at least one table or collection."""
    if isinstance(schema, str):
        try:
            schema = json.loads(schema)
        except (TypeError, ValueError):
            return False
    if not isinstance(schema, dict):
        return False
    return next(_iter_schema_objects(schema), None) is not None


def count_schema_objects(schema: Any, object_type: str = "tables") -> int:
    """Count discovered tables or collections, including nested schemas."""
    if object_type not in ("tables", "collections"):
        raise ValueError("object_type must be tables or collections")
    if isinstance(schema, str):
        try:
            schema = json.loads(schema)
        except (TypeError, ValueError):
            return 0
    if not isinstance(schema, dict):
        return 0
    return sum(1 for kind, _, _ in _iter_schema_objects(schema) if kind == object_type)


def _entity_category(object_name: str) -> Optional[str]:
    normalized = re.sub(r"[^a-z0-9]+", "_", object_name.lower()).strip("_")
    short_name = normalized.rsplit(".", 1)[-1]
    for category, aliases in _ENTITY_ALIASES.items():
        if short_name in aliases:
            return category
        if short_name.endswith("_records") and short_name[:-8] in aliases:
            return category
    return None


def build_business_data_map(connections: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Build an allowlisted map with entity sources, key fields and discovered relationships."""
    entities: Dict[str, Dict[str, Any]] = {
        key: {"source_of_truth": None, "source_of_truth_status": "unassigned", "sources": []}
        for key in _ENTITY_ALIASES
    }
    unmapped = []
    relationships = []
    for connection in connections:
        raw_schema = connection.get("schema_analysis") or {}
        if isinstance(raw_schema, str):
            try:
                raw_schema = json.loads(raw_schema)
            except (TypeError, ValueError):
                raw_schema = {}
        schema = sanitize_schema_metadata(raw_schema)
        if not schema:
            continue

        connection_status = str(connection.get("status") or "unknown")
        is_readonly = connection.get("is_readonly")
        read_evidence = "verified_at_discovery" if connection_status == "verified" else "not_verified"
        write_evidence = "unsupported_read_only" if is_readonly is True else "not_probed"

        for object_type, item, schema_name in _iter_schema_objects(schema):
            object_name = _safe_name(item.get("name"))
            fields, primary_keys, foreign_keys = [], [], []
            columns = item.get("columns") or item.get("fields") or []
            for column in columns if isinstance(columns, list) else []:
                if not isinstance(column, dict):
                    continue
                field_name = _safe_name(column.get("name"), 200)
                field = {"name": field_name, "type": _safe_name(column.get("type"), 100)}
                for flag in ("nullable", "primary_key", "is_primary_key", "foreign_key", "is_foreign_key"):
                    if flag in column:
                        field[flag] = column[flag]
                fields.append(field)
                if column.get("primary_key") is True or column.get("is_primary_key") is True:
                    primary_keys.append(field_name)
                if column.get("foreign_key") is True or column.get("is_foreign_key") is True:
                    foreign_keys.append(field_name)

            source = {
                "connection_id": str(connection.get("id") or ""),
                "connection_name": str(connection.get("name") or "")[:255],
                "integration_type": str(connection.get("integration_type") or "")[:100],
                "connection_status": connection_status,
                "read_access_evidence": read_evidence,
                "write_access": write_evidence,
                "object_type": object_type[:-1],
                "object_name": object_name,
                "schema_name": str(schema_name)[:200] if schema_name else None,
                "fields": fields[:100],
                "identifiers": {"primary_keys": primary_keys, "foreign_keys": foreign_keys},
                "schema_version": schema.get("schema_version"),
                "schema_hash": schema.get("schema_hash"),
            }
            category = _entity_category(object_name)
            if category:
                entities[category]["sources"].append(source)
            else:
                unmapped.append(source)

        def collect_relationships(node: Dict[str, Any], schema_name: Optional[str] = None) -> None:
            for relationship in _sanitize_relationships(node.get("relationships")):
                relationships.append({
                    "connection_id": str(connection.get("id") or ""),
                    "connection_name": str(connection.get("name") or "")[:255],
                    "integration_type": str(connection.get("integration_type") or "")[:100],
                    "connection_status": connection_status,
                    "read_access_evidence": read_evidence,
                    "write_access": write_evidence,
                    "schema_name": schema_name,
                    **relationship,
                })
            nested = node.get("schemas")
            if isinstance(nested, list):
                for item in nested:
                    if isinstance(item, dict):
                        nested_name = str(item.get("name") or schema_name or "")[:200] or None
                        collect_relationships(item, nested_name)
        collect_relationships(schema)

    return {
        "entities": entities,
        "unmapped_objects": unmapped,
        "relationships": relationships,
        "source_of_truth_policy": "Unassigned until explicitly verified by the tenant; discovery alone does not establish authority.",
    }
