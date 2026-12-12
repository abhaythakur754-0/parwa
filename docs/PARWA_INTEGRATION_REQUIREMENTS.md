# PARWA integration requirements checklist

## Purpose

PARWA owns the customer-facing checklist and the connection evidence. The external CRM Analyser identifies what support information and systems a company may need; PARWA compares those requirements with its own tenant-scoped integrations and database schema discoveries, records customer answers, and guides connection through the existing provider catalogue and Superglue fallback.

This is an extension of the existing integration flow. It does not add an agent or create a second integration registry.

## Expected Analyzer payload

PARWA accepts data requirements under `data_requirements`, `information_requirements`, `required_information`, `data_needs`, `requirements`, or `information_needed`. It separately accepts `database_requirements` and knowledge/policy gaps under `knowledge_requirements`, `knowledge_gaps`, `document_requirements`, `policy_requirements`, or `policy_gaps`. It also checks nested `work_order`, `analysis`, `result`, `data_inventory`, and `company_analysis` objects.

Recommended shape:

```json
{
  "data_requirements": [
    {
      "id": "order-status",
      "title": "Order and shipment status",
      "description": "The support team needs the latest order and delivery state.",
      "why_needed": "Customers frequently ask where their order is.",
      "category": "orders",
      "priority": "high",
      "confidence": "high",
      "evidence": ["Repeated order-status questions in the analyzed support history"],
      "suggested_systems": [
        {"key": "shopify", "name": "Shopify", "category": "ecommerce"},
        {"key": "shipstation", "name": "ShipStation", "category": "shipping"}
      ],
      "integration_keys": ["shopify", "shipstation"],
      "data_entities": ["orders", "shipments"]
    }
  ]
}
```

Requirements should be concise business-level summaries. Do not include sample customer records, ticket excerpts, credentials, raw database rows, or private field values. A suggested platform is a possibility, not proof that the company uses it. One connected system may satisfy several requirements.

## Customer answer states

| State | Meaning |
|---|---|
| `already_connected` | Computed by PARWA from verified tenant evidence; customers cannot set it directly. |
| `already_provided_elsewhere` | Customer says the information exists in another source; PARWA still needs to verify access. |
| `available_not_connected` | Customer says a source exists but is not connected; dashboard offers the existing connector flow. |
| `not_sure` | Customer does not know where the information lives. |
| `not_available` | Customer says the information is not currently available. |
| `other` | Customer identifies a different/custom source or adds context. |

The customer answer is stored as `customer_response.status`, with optional `source_system` and `notes`. A customer answer never changes PARWA's verified connection status.

## PARWA evidence rules

- A provider integration with status `verified` can satisfy a provider-only requirement. It does not prove that every requested field or write permission is available.
- If a requirement names exact entities or fields, PARWA checks them against one verified database schema; requested fields must belong to the matching entity objects. PARWA does not combine partial evidence from unrelated tables or different databases.
- If a requirement needs write or read/write access, schema discovery alone is insufficient. PARWA keeps the requirement open until the relevant operation permission is verified.
- Legacy `active` or `connected` provider rows are displayed as connected but needing verification; they are not promoted to `already_connected`.
- Schema discovery is evidence of structure found at discovery time. It does not prove every current read/write capability or data freshness.
- An analyser recommendation, customer answer, provider catalogue entry, or unverified connection is never enough to mark a requirement as already connected.
- All requirement reads and updates are scoped to the authenticated user's `company_id`; only owners/admins can use the checklist endpoints.

## PARWA API

- `GET /api/integrations/requirements`: return the latest saved analysis requirements reconciled with current tenant integrations and DB schema metadata.
- `PATCH /api/integrations/requirements/{requirement_id}`: save a customer answer. The accepted customer states are `already_provided_elsewhere`, `available_not_connected`, `not_sure`, `not_available`, and `other`. Attempts to override an already-verified PARWA connection are rejected.

Requirements are stored on the existing `CRMAnalysisResult.integration_requirements` JSON field, added by migration `051_integration_requirements`.

## Current integration boundary

The external CRM Analyser remains a separate service and was not modified in this PARWA implementation. A live synthetic analysis on 2026-12-11 returned 4 structured data requirements, 3 database requirements, and 10 knowledge/policy gaps; PARWA's live contract check passed. PARWA also preserves a vendor-less `category: "custom"` recommendation by routing it to the existing Superglue custom-provider form. The full customer journey still requires successful live provider verification before a connection can be marked verified.


## Generic custom-provider recommendations

If the analyser identifies a needed capability but cannot name the vendor, it may return a recommendation with `category: "custom"`, a useful `reason` and `business_impact`, and no `name` or `integration_key`. PARWA preserves this as **Custom integration** and opens the existing Superglue custom-provider form. It does not invent a vendor or mark the connection as verified. The customer still supplies the provider URL and credentials, and PARWA verifies the provider before updating connection status.


## Connection evidence consistency

PARWA now returns an explicit `is_verified` value for native integration rows and `metadata.local_verified` for Superglue-managed rows. The dashboard uses that PARWA-owned evidence rather than treating every legacy `active` status as verified. A legacy active row counts as verified only when its stored health check records `success: true` and a test timestamp. Database schema evidence is also matched only against a verified connection of the requested database type when the analyser specifies one.


A schema match alone does not satisfy a requirement that specifies near-real-time or other explicit freshness. Field-only requirements are satisfied only when all requested fields coexist on one table/collection; fields scattered across unrelated entities do not count as a match. PARWA keeps these cases open until the relevant freshness or entity-level evidence is available.


## Live verification status — 2026-12-11

CI run `48776418110` on tested code commit `0ae88b4b7f566834c8fbf4f4a374a22774b0ae78` passed: 618 backend unit tests, 114 security tests, 34 mocked Superglue client contract tests, 18 action-safety tests, 3 disconnect-cleanup tests, frontend checks, and verified source packaging. Browser Backend E2E run `48774295304` passed 8 tests. Historical live CRM Analyser and Superglue provider lifecycle checks passed on run `48733993653` before the stricter archive-backed verifier.

The new archive-only live integration run `48774295281` is **BLOCKED at credential preflight**: GitHub Actions reported `SUPERGLUE_ARCHIVE_INGEST_TOKEN` and `SUPERGLUE_ARCHIVE_READ_TOKEN` empty. The provider lifecycle step was skipped, so no Superglue call or archive request was made. Configure those two secret values in GitHub Actions and as backend runtime environment variables, then run the archive-only synthetic provider lifecycle once. Do not repeat the already-passed CRM Analyser, Superglue catalogue, or tenant namespace smoke checks. The old **Store run results** guidance is obsolete; PARWA now uses the existing `sg-queue` archive.

The current OSS runtime still does not provide managed OAuth for OAuth-only providers; the catalogue blocks those providers instead of claiming they are connected. Knowledge/policy requirements can be linked to completed tenant-owned documents, but a link alone does not prove content coverage. Write permissions, live data freshness, and actual customer database access are not inferred from schema discovery or a connection test.
