# PARWA Integration Platform — Day 4

## Scope
Day 4 adds structural schema freshness and a tenant-scoped Business Data Map using the existing DBConnection schema cache. It does not create a second integration registry or copy customer records.

## Schema discovery
- Superglue remains the discovery provider.
- Existing allowlist sanitization remains the persistence boundary.
- A SHA-256 fingerprint covers structural metadata (tables, collections, schemas, fields, types and relationships), excluding timestamps and summaries.
- schema_version starts at 1 and increments only when the structural fingerprint changes.
- analyzed_at records the latest successful discovery; schema_changed_at records the latest structural change.

## Business Data Map
GET /api/integrations/data-map groups recognized customer, ticket, order, payment and product objects by tenant database connection. Each entity's source_of_truth remains unassigned. Discovery shows where an object exists; it does not establish business authority. Unrecognized objects are returned under unmapped_objects.

## Health evidence
GET /api/integrations/health now reports database schema version/freshness and capability evidence. A successful schema discovery is labelled verified_at_discovery, not live proof of current read access. Writes are unsupported_read_only for read-only database connections and otherwise not_probed. Generic provider status is not treated as proof of read or write capability.

## Privacy and tenancy
Only DBConnection rows owned by the authenticated company are queried. The map contains object names and field names/types, never sample rows or field values. No new database table or migration is required.
