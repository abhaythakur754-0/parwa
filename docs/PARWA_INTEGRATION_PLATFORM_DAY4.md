# PARWA Integration Platform — Day 4

## Scope
Day 4 adds structural schema freshness and a tenant-scoped Business Data Map using the existing DBConnection schema cache. It does not create a second integration registry or copy customer records.

## Schema discovery
- Superglue remains the discovery provider.
- Existing allowlist sanitization remains the persistence boundary.
- A SHA-256 fingerprint covers structural metadata (tables, collections, nested schemas, fields, types and relationships), excluding timestamps and free-form summaries.
- Nested schema objects are retained and flattened into the map without copying descriptions, examples or row values.
- schema_version starts at 1 and increments only when the structural fingerprint changes.
- analyzed_at records the latest successful discovery; schema_changed_at records the latest structural change.

## Business Data Map
GET /api/integrations/data-map groups recognized customer, ticket, order, payment and product objects by tenant database connection. Sources include field types, primary/foreign-key identifiers, schema identity and connection status. Each source records read evidence as verified_at_discovery or not_verified and write evidence as unsupported_read_only or not_probed; neither label claims a live read/write probe. Discovered foreign-key relationships carry the same connection evidence. Each entity's source_of_truth remains unassigned. Discovery shows where an object exists; it does not establish business authority or invent links between separate systems. Unrecognized objects are returned under unmapped_objects.

## Health evidence
GET /api/integrations/health reports integration authentication state, the timestamp and outcome of the last explicit credential test, circuit-breaker/rate-limit degradation, and database schema version and age. OAuth/401/expired-credential failures are surfaced as reauthorization_required. Provider credential tests prove connectivity/authentication at test time, not a specific read or write operation; provider read/write capabilities therefore remain not_probed. Database schema discovery is labelled verified_at_discovery, not live proof of current read access. Writes are unsupported_read_only for read-only database connections and otherwise not_probed. No background polling, current live database reachability probe or provider write is claimed. Connection and map evidence describe the last successful discovery/test, and users can trigger explicit connection tests.

## Privacy and tenancy
Only DBConnection rows owned by the authenticated company are queried. The map contains object names, field names/types, key flags and structural relationships, never sample rows, examples or field values. Health-test timestamps are stored in the existing integration settings JSON; no new database table or migration is required.
