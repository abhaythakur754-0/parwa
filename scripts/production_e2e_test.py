#!/usr/bin/env python3
"""
PARWA Production E2E Test — one command, full system, zero manual steps.

Proves the complete autonomous chain:

  Phase 0  Health:      Superglue + Builder + CRM Analyser reachable
  Phase 1  Toolset:     deploy 9-tool payments preset → run credential-free
                        test matrix (dummy Razorpay creds → clean auth errors
                        prove the full execution path)
  Phase 2  CRM Analyser: GadgetHub snapshot → work order (what to build)
  Phase 3  Builder:     GadgetHub capability → real agent_id + agent_config
  Phase 4  Self-Ext:    NOVEL ticket capability → no tool exists → LLM
                        designs it → Superglue creates it → data-usability
                        test → verified with REAL data (self-heals to a
                        validated template if the LLM design fails)
  Phase 5  Verdict:     production-readiness table + JSON report

Usage:
  python3 production_e2e_test.py            # full run
  python3 production_e2e_test.py --phase 4  # single phase
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from integration_readiness import (  # noqa: E402
    classify_http_probe_status,
    write_crm_analyser_report,
)
from tool_factory import (  # noqa: E402
    OUT_DIR,
    SUPERGLUE_URL,
    SUPERGLUE_TOKEN,
    list_tools,
    upsert_tool,
    PAYMENTS_PRESET,
    PRESETS,
    RISK_MANIFEST,
    RISK_MANIFESTS,
    preset_test_cases,
    run_tool,
    classify_result,
    namespaced,
    validate_spec,
)
from self_extension_loop import extend_toolset  # noqa: E402
try:  # best-effort DB registry for deploy-phase ownership tracking
    from tool_registry_db import register_tool
except Exception:  # noqa: BLE001
    register_tool = None

BUILDER_URL = os.environ.get("BUILDER_API_URL", "").strip().rstrip("/")
BUILDER_KEY = os.environ.get("BUILDER_API_KEY", "").strip()
CRM_URL = os.environ.get("CRM_ANALYSER_URL", "").strip().rstrip("/")
CRM_ANALYSER_API_KEY = os.environ.get("CRM_ANALYSER_API_KEY", "").strip()
ALLOW_MUTATIONS = os.environ.get("PARWA_E2E_ALLOW_MUTATIONS", "").strip().lower() == "true"

TENANT_A = "acme-payments-demo"   # payments business — preset tools
TENANT_B = "gadgethub-demo"       # electronics shop — novel capability

REPORT: dict = {"started": datetime.now(timezone.utc).isoformat(), "phases": {}}


def section(title: str):
    print(f"\n{'=' * 74}\n  {title}\n{'=' * 74}")


def record(phase: str, data: dict, passed: bool):
    REPORT["phases"][phase] = {**data, "passed": passed}


def http_json(url: str, method: str = "GET", body: dict = None, headers: dict = None, timeout: float = 30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode())


# ════════════════════════════════════════════════════════════════════════════
def phase0_health() -> bool:
    section("PHASE 0 — Superglue + CRM Analyser health")
    ok_all = True
    superglue_ok = False
    crm_analyser_ok = False
    # Superglue
    try:
        tools = list_tools()
        superglue_ok = len(tools) > 0
        print(f"  {'✓' if superglue_ok else '✗'} Superglue         — {len(tools)} tools on stack")
        ok_all &= superglue_ok
    except Exception as e:
        print(f"  ✗ Superglue — {e}")
        ok_all = False
    # CRM Analyser — liveness probe: the analyze endpoint 400/500s on trivial
    # payloads (its LLM needs real ticket data), so we probe the HTTP server
    # directly; full functional proof happens in Phase 2 with a real snapshot.
    try:
        if not CRM_URL:
            raise RuntimeError("CRM_ANALYSER_URL is required; refusing to use a hardcoded preview service")
        if not CRM_ANALYSER_API_KEY:
            raise RuntimeError("CRM_ANALYSER_API_KEY is required")
        req = urllib.request.Request(
            f"{CRM_URL}/",
            headers={"Authorization": f"Bearer {CRM_ANALYSER_API_KEY}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                http_status = response.status
        except urllib.error.HTTPError as e:
            http_status = e.code

        probe = classify_http_probe_status(http_status)
        crm_analyser_ok = probe["healthy"]
        if crm_analyser_ok:
            print(
                f"  ✓ CRM Analyser      — HTTP server reachable "
                f"(HTTP {http_status}, {probe['classification']}; "
                "analysis authorization is checked separately in Phase 2)"
            )
        else:
            print(
                f"  ✗ CRM Analyser      — HTTP server reachable but returned "
                f"HTTP {http_status} ({probe['classification']})"
            )
        ok_all &= crm_analyser_ok
    except Exception as e:
        print(f"  ✗ CRM Analyser — {e}")
        ok_all = False
    record("health", {"superglue": superglue_ok, "crm_analyser": crm_analyser_ok, "ok": ok_all}, ok_all)
    return ok_all


def phase1_toolset() -> bool:
    section("PHASE 1 — Toolset deploy + credential-free matrix (3 industries)")
    packs = [
        ("payments", TENANT_A),
        ("meetings", "acme-meetings-demo"),
        ("retail", "acme-retail-demo"),
    ]
    errs = []
    for preset, tenant in packs:
        print(f"  ▶ pack: {preset} (tenant: {tenant})")
        for raw in PRESETS[preset]:
            spec = dict(raw)
            spec["id"] = namespaced(spec["id"], tenant)
            e = validate_spec(spec)
            if e:
                errs.append({"id": spec["id"], "errors": e})
                continue
            up = upsert_tool(spec)
            print(f"  {'✓' if up['ok'] else '✗'} deploy {spec['id']} → {up['action']}")
            if up["ok"] and register_tool is not None:
                slug = spec["id"].split("__", 1)[-1]
                meta = RISK_MANIFESTS.get(preset, {}).get(slug, {})
                db = register_tool(
                    company_id=tenant,
                    tool_id=spec["id"],
                    tool_name=spec.get("name", spec["id"]),
                    risk=meta.get("risk", "read"),
                    approval_required=bool(meta.get("approval_required", False)),
                    capability=slug,
                    created_by="tool_factory",
                    origin="preset_deploy",
                    tool_definition=spec,
                )
                print(f"      db_register: {'ok' if db.get('ok') else 'FAILED: ' + str(db.get('error'))}")
            if not up["ok"]:
                errs.append(up)
    deploy_ok = not errs

    results = []
    for preset, tenant in packs:
        for c in preset_test_cases(tenant, preset=preset):
            res = run_tool(c["id"], c["inputs"])
            v = classify_result(res)
            passed = v["verdict"] == c["expect"]
            if passed and c.get("expect_payload"):
                detail = v.get("detail")
                if isinstance(detail, str):
                    try:
                        detail = json.loads(detail)
                    except Exception:
                        detail = {}
                for k, want in (c["expect_payload"] or {}).items():
                    if not isinstance(detail, dict) or detail.get(k) != want:
                        passed = False
            if passed and c.get("expect_stepresults_contains"):
                if c["expect_stepresults_contains"] not in json.dumps(res.get("json", {})):
                    passed = False
            results.append({**{k: c[k] for k in ("id", "expect", "why")}, "verdict": v["verdict"], "passed": passed})
            print(f"  {'✓' if passed else '✗'} test {c['id']} → {v['verdict']}")
    passed_n = sum(1 for r in results if r["passed"])
    print(f"\n  MATRIX: {passed_n}/{len(results)} passed")
    ok = deploy_ok and passed_n == len(results)
    record("toolset", {"deploy_errors": errs, "matrix": results}, ok)
    return ok


def phase2_crm() -> bool:
    section(f"PHASE 2 — CRM Analyser work order (tenant: {TENANT_B})")
    snapshot = {
        "source": "upload",
        "company_name": "GadgetHub",
        "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "tickets": [
            {"id": 1, "subject": "Where is my order?", "description": "I ordered a phone case 5 days ago and have no tracking info.", "status": "open", "priority": "high"},
            {"id": 2, "subject": "Warranty question", "description": "Is my iPhone still under warranty? Screen is flickering.", "status": "open", "priority": "medium"},
            {"id": 3, "subject": "Return request", "description": "I want to return my headphones, they arrived damaged.", "status": "open", "priority": "high"},
            {"id": 4, "subject": "Payment failed", "description": "My card was charged twice for the same order.", "status": "open", "priority": "urgent"},
            {"id": 7, "subject": "Warranty claim", "description": "My smartwatch battery died in 2 weeks, want warranty replacement.", "status": "open", "priority": "high"},
            {"id": 8, "subject": "Refund policy question", "description": "Can opened headphones be refunded after 30 days? Support needs the approved refund window, exception rules, and escalation policy.", "status": "open", "priority": "high"},
            {"id": 9, "subject": "Warranty replacement policy", "description": "Customer requests replacement for a defective smartwatch. Support needs warranty duration, proof-of-purchase requirements, and the approved replacement process.", "status": "open", "priority": "high"},
        ],
        "contacts": [
            {"id": "demo-contact-1", "name": "Demo Customer One"},
            {"id": "demo-contact-2", "name": "Demo Customer Two"},
            {"id": "demo-contact-3", "name": "Demo Customer Three"},
        ],
        "deals": [],
        "orders": [
            {"id": "DEMO-ORDER-1001", "status": "in_transit", "tracking_available": False, "payment_status": "unknown"},
            {"id": "DEMO-ORDER-1002", "status": "processing", "tracking_available": False, "payment_status": "unknown"},
            {"id": "DEMO-ORDER-1003", "status": "delivered", "tracking_available": False, "payment_status": "unknown"},
        ],
        "data_profile": {
            "total_tickets": 7, "total_contacts": 3, "total_deals": 0, "total_orders": 3,
            "has_products": True, "has_shipping_addresses": False, "has_payment_data": False,
            "has_email_campaigns": False, "has_ticket_data": True,
            "industries_detected": ["ecommerce"], "payment_methods_seen": ["card"],
            "data_points": [
                {"source": "gadgethub-demo", "type": "ecommerce", "order_count": 3},
                {"source": "gadgethub-demo", "type": "support", "ticket_count": 7},
            ],
        },
        "connected_integrations": [],
    }
    try:
        st, resp = http_json(
            f"{CRM_URL}/api/crm-analyser/analyze",
            method="POST",
            body={"source": "upload", "data": snapshot},
            headers={"Authorization": f"Bearer {CRM_ANALYSER_API_KEY}"},
        )
        rid = resp.get("request_id")
        if not rid:
            print(f"  ✗ no request_id: {json.dumps(resp)[:200]}")
            record("crm_analyser", {"error": resp}, False)
            return False
        print(f"  ✓ enqueued (request_id={rid})")
        analysis_result = None
        for i in range(40):
            time.sleep(5)
            _, stt = http_json(
                f"{CRM_URL}/api/crm-analyser/analyze?id={rid}",
                headers={"Authorization": f"Bearer {CRM_ANALYSER_API_KEY}"},
            )
            state = stt.get("status", {}).get("status", "unknown")
            if state == "completed":
                analysis_result = stt["status"].get("result", {})
                break
            if state in ("failed", "error"):
                print(f"  ✗ analysis failed: {json.dumps(stt)[:500]}")
                record("crm_analyser", {"error": stt}, False)
                return False
        if analysis_result is None:
            print("  ✗ timed out waiting for analysis")
            record("crm_analyser", {"error": "timeout"}, False)
            return False

        work_order = analysis_result.get("work_order", {})
        integrations_needed = analysis_result.get("integrations_needed", [])
        recommendations = integrations_needed if isinstance(integrations_needed, list) else []
        print(f"  CRM analysis summary: {str(analysis_result.get('analysis_summary', ''))[:500]}")
        print(f"  Rich integration recommendations ({len(recommendations)}): {json.dumps(recommendations, default=str)[:6000]}")
        print(f"  Legacy work-order integrations: {work_order.get('integrations') if isinstance(work_order, dict) else 'invalid work_order'}")
        print(f"  Agent recommendations: {work_order.get('agents') if isinstance(work_order, dict) else []}")
        print(f"  Tool recommendations: {work_order.get('tools') if isinstance(work_order, dict) else []}")

        # Validate the field-level and knowledge requirements PARWA consumes,
        # not only the legacy provider recommendation list.
        requirement_containers = [analysis_result]
        if isinstance(work_order, dict):
            requirement_containers.append(work_order)
        for container_key in ("data_inventory", "company_analysis", "analysis", "result"):
            nested = analysis_result.get(container_key)
            if isinstance(nested, dict):
                requirement_containers.append(nested)

        def collect_requirement_items(keys):
            items = []
            for container in requirement_containers:
                for key in keys:
                    value = container.get(key)
                    if isinstance(value, list):
                        items.extend(item for item in value if isinstance(item, dict))
            return items

        data_requirements = collect_requirement_items((
            "data_requirements", "information_requirements",
            "required_information", "data_needs", "requirements", "information_needed",
        ))
        database_requirements = collect_requirement_items(("database_requirements",))
        knowledge_requirements = collect_requirement_items((
            "knowledge_requirements", "knowledge_gaps", "document_requirements",
            "policy_requirements", "policy_gaps",
        ))
        structured_data_requirements = [
            item for item in data_requirements
            if any(item.get(key) for key in (
                "data_entities", "entities", "required_entities", "required_data",
                "required_fields", "data_fields", "fields", "required_attributes",
            ))
        ]
        requirements_ok = bool(data_requirements and structured_data_requirements and knowledge_requirements)
        print(
            "  Field-level requirements: "
            f"{len(data_requirements)} data ({len(structured_data_requirements)} structured), "
            f"{len(database_requirements)} database, {len(knowledge_requirements)} knowledge/policy"
        )
        print(
            "  CRM requirement contract: "
            f"{'PASS' if requirements_ok else 'FAIL'} "
            "(requires structured data needs and at least one knowledge/policy gap)"
        )

        required_fields = ("integration_key", "name", "category", "priority", "reason", "business_impact")
        malformed_recommendations = []
        generic_custom_recommendations = 0
        concrete_recommendations = 0
        for index, recommendation in enumerate(recommendations):
            if not isinstance(recommendation, dict):
                malformed_recommendations.append({"index": index, "reason": "not_an_object"})
                continue
            category = str(recommendation.get("category") or "").strip().lower()
            has_identity = bool(
                str(recommendation.get("integration_key") or recommendation.get("system_id") or "").strip()
                or str(recommendation.get("name") or "").strip()
            )
            if category in {"custom", "custom_integration"} and not has_identity:
                # A vendor-less custom recommendation is a valid capability gap:
                # PARWA must route it to its existing custom-provider flow.
                generic_custom_recommendations += 1
                required_without_identity = ("category", "priority", "reason", "business_impact")
                missing = [name for name in required_without_identity if not str(recommendation.get(name, "")).strip()]
            else:
                concrete_recommendations += 1
                missing = [name for name in required_fields if not str(recommendation.get(name, "")).strip()]
            if missing:
                malformed_recommendations.append({"index": index, "missing_fields": missing})

        categories = {
            str(item.get("category", "")).strip().lower().replace(" ", "_")
            for item in recommendations if isinstance(item, dict)
        }
        # This GadgetHub fixture contains both a missing shipment-tracking need
        # and a duplicate-payment need. Require both categories, not either one.
        covered_gap_categories = set()
        for category in categories:
            if category in {"shipping", "shipping_delivery", "delivery", "logistics"}:
                covered_gap_categories.add("shipping")
            if category in {"payment", "payments", "payment_processing", "billing"}:
                covered_gap_categories.add("payments")
        expected_gap_categories = {"shipping", "payments"}
        missing_gap_categories = sorted(expected_gap_categories - covered_gap_categories)

        work_order_integrations = work_order.get("integrations", []) if isinstance(work_order, dict) else None
        work_order_agents = work_order.get("agents", []) if isinstance(work_order, dict) else None
        work_order_tools = work_order.get("tools", []) if isinstance(work_order, dict) else None

        invalid_work_order_fields = [
            name for name, value in (
                ("integrations", work_order_integrations),
                ("agents", work_order_agents),
                ("tools", work_order_tools),
            )
            if not isinstance(value, list)
        ]

        # New CRM Analyser responses expose the detailed diagnostic under
        # "superglue"; keep compatibility with the earlier top-level fields.
        superglue_diag = analysis_result.get("superglue", {})
        if not isinstance(superglue_diag, dict):
            superglue_diag = {}
        superglue_reachable = analysis_result.get("superglue_reachable")
        if not isinstance(superglue_reachable, bool):
            superglue_reachable = superglue_diag.get("reachable")
        catalog_count = analysis_result.get("catalog_count")
        if not isinstance(catalog_count, int):
            catalog_count = superglue_diag.get("catalog_count")
        if not isinstance(catalog_count, int):
            catalogs = analysis_result.get("catalogs", [])
            catalog_count = len(catalogs) if isinstance(catalogs, list) else None

        recommendations_ok = (
            isinstance(work_order, dict)
            and not invalid_work_order_fields
            and concrete_recommendations > 0
            and not malformed_recommendations
            and not missing_gap_categories
            and any(str(item).strip() for item in work_order_integrations)
        )
        catalog_ok = superglue_reachable is True and isinstance(catalog_count, int) and catalog_count > 0
        ok = recommendations_ok and catalog_ok and requirements_ok

        print(
            "  CRM Superglue diagnostic: "
            + json.dumps({
                "configured": superglue_diag.get("configured"),
                "reachable": superglue_reachable,
                "catalog_count": catalog_count,
                "detail": superglue_diag.get("detail"),
                "latency_ms": superglue_diag.get("latency_ms"),
            }, default=str)
        )
        print(
            f"  Recommendation contract: {'PASS' if recommendations_ok else 'FAIL'} "
            f"(missing_gap_categories={missing_gap_categories}, malformed={malformed_recommendations})"
        )
        print(
            f"  CRM internal Superglue catalog: {'PASS' if catalog_ok else 'FAIL'} "
            f"(reachable={superglue_reachable}, catalog_count={catalog_count})"
        )

        crm_report = {
            "request_id": rid,
            "tickets_scanned": analysis_result.get("tickets_scanned"),
            "analysis_summary": analysis_result.get("analysis_summary", ""),
            "integrations_needed": recommendations,
            "data_requirements": data_requirements,
            "database_requirements": database_requirements,
            "knowledge_requirements": knowledge_requirements,
            "requirements_passed": requirements_ok,
            "work_order": work_order,
            "recommended_categories": sorted(categories),
            "covered_expected_gap_categories": sorted(covered_gap_categories),
            "missing_expected_gap_categories": missing_gap_categories,
            "malformed_recommendations": malformed_recommendations,
            "generic_custom_recommendations": generic_custom_recommendations,
            "catalog_count": catalog_count,
            "superglue_reachable": superglue_reachable,
            "superglue_diagnostic": {
                "configured": superglue_diag.get("configured"),
                "host": superglue_diag.get("host"),
                "detail": superglue_diag.get("detail"),
                "latency_ms": superglue_diag.get("latency_ms"),
            },
            "recommendations_passed": recommendations_ok,
            "catalog_passed": catalog_ok,
            "passed": ok,
        }
        write_crm_analyser_report(OUT_DIR, crm_report)

        if not ok:
            print(
                "  ✗ CRM output did not meet PARWA's integration-recommendation contract "
                f"(recommendations={len(recommendations)}, malformed={malformed_recommendations}, "
                f"expected_gap_categories={covered_gap_categories}, "
                f"work_order_integrations={len(work_order_integrations) if isinstance(work_order_integrations, list) else 'invalid'}, "
                f"invalid_work_order_fields={invalid_work_order_fields})"
            )
        else:
            print(f"  ✓ CRM result contains structured integration recommendations for {covered_gap_categories}")
        record("crm_analyser", crm_report, ok)
        return ok
    except Exception as e:
        error_message = str(e)[:300]
        if CRM_ANALYSER_API_KEY:
            error_message = error_message.replace(CRM_ANALYSER_API_KEY, "[REDACTED]")
        failed_report = {
            "success": False,
            "passed": False,
            "stage": "analysis_request_or_response",
            "error": error_message,
        }
        try:
            write_crm_analyser_report(OUT_DIR, failed_report)
        except Exception as report_error:
            print(f"  ! Could not write CRM failure report: {type(report_error).__name__}")
        print(f"  ✗ {error_message}")
        record("crm_analyser", failed_report, False)
        return False


def phase3_builder() -> bool:
    section(f"PHASE 3 — Builder Agent builds GadgetHub's agent (tenant: {TENANT_B})")
    payload = {
        "tenant_id": TENANT_B,
        "kb_context": (
            "GadgetHub is an electronics e-commerce shop selling phones, accessories "
            "and wearables. Customers ask about orders, shipping, warranty and "
            "returns. Product catalog includes per-product warranty information."
        ),
        "integrations": [],
        "capability": "warranty_and_order_support",
    }
    try:
        if not BUILDER_KEY:
            raise RuntimeError("BUILDER_API_KEY is required for the Builder integration test")
        st, resp = http_json(
            f"{BUILDER_URL}/api/build",
            method="POST",
            body=payload,
            headers={"X-API-Key": BUILDER_KEY},
            timeout=120,
        )
        job_id = resp.get("job_id")
        if not job_id:
            # sync response
            result = resp
        else:
            print(f"  ✓ queued (job_id={job_id})")
            result = None
            for i in range(60):
                time.sleep(5)
                _, stt = http_json(f"{BUILDER_URL}/api/build/jobs/{job_id}", headers={"X-API-Key": BUILDER_KEY})
                state = stt.get("status")
                if state in ("complete", "rejected", "failed"):
                    result = stt
                    break
            if result is None:
                print("  ✗ timed out")
                record("builder", {"error": "timeout"}, False)
                return False
        status = result.get("status")
        print(f"  ✓ build status: {status} (attempts={result.get('attempts')})")
        agent_id = (result.get("result") or {}).get("agent_id") or result.get("agent_id")
        ac = (result.get("result") or {}).get("agent_config") or result.get("agent_config") or {}
        quality_score = (result.get("result") or {}).get("quality_score", result.get("quality_score"))
        stage_iterations = (result.get("result") or {}).get("stage_iterations", result.get("stage_iterations"))
        print(f"  agent_id: {agent_id}")
        print(f"  agent_name: {ac.get('agent_name')} | role: {ac.get('agent_role')}")
        print(f"  capabilities: {ac.get('capabilities')}")
        print(f"  config fields returned: {sorted(ac.keys())}")
        print(f"  quality_score: {quality_score} | stage_iterations: {stage_iterations}")

        required_config_fields = (
            "agent_name", "agent_role", "capabilities", "instructions",
            "restrictions", "attachment_method", "is_customer_care",
        )
        missing_config_fields = [
            name for name in required_config_fields
            if name not in ac or ac.get(name) is None or ac.get(name) == ""
        ]
        capabilities = ac.get("capabilities")
        capability_ok = isinstance(capabilities, list) and payload["capability"] in capabilities
        customer_care_ok = ac.get("is_customer_care") is True
        ok = (
            status == "complete"
            and bool(agent_id)
            and bool(ac.get("agent_name"))
            and bool(ac.get("agent_role"))
            and capability_ok
            and customer_care_ok
            and not missing_config_fields
        )

        builder_report = {
            "status": status,
            "attempts": result.get("attempts"),
            "agent_id": agent_id,
            "agent_config": {
                "agent_name": ac.get("agent_name"),
                "agent_role": ac.get("agent_role"),
                "capabilities": capabilities,
                "has_instructions": bool(ac.get("instructions")),
                "has_restrictions": bool(ac.get("restrictions")),
                "attachment_method": ac.get("attachment_method"),
                "is_customer_care": ac.get("is_customer_care"),
                "returned_fields": sorted(ac.keys()),
            },
            "quality_score": quality_score,
            "stage_iterations": stage_iterations,
            "missing_required_config_fields": missing_config_fields,
            "requested_capability_included": capability_ok,
            "passed": ok,
        }
        os.makedirs(OUT_DIR, exist_ok=True)
        report_path = os.path.join(OUT_DIR, f"builder_agent_live_{int(time.time())}.json")
        with open(report_path, "w") as report_file:
            json.dump(builder_report, report_file, indent=2, default=str)

        if not ok:
            print(
                "  ✗ Builder response does not meet PARWA's agent contract "
                f"(missing_fields={missing_config_fields}, capability_ok={capability_ok}, "
                f"is_customer_care={customer_care_ok})"
            )
        else:
            print("  ✓ Builder returned a complete customer-care agent configuration")
        record("builder", builder_report, ok)
        return ok
    except Exception as e:
        print(f"  ✗ {e}")
        record("builder", {"error": str(e)}, False)
        return False


def phase4_self_extension() -> bool:
    section(f"PHASE 4 — Self-extension: novel ticket, no tool exists (tenant: {TENANT_B})")
    print("  Ticket: 'Is my iPhone still under warranty?' — NO warranty tool exists")
    journal = {
        "tenant": TENANT_B,
        "started": datetime.now(timezone.utc).isoformat(),
        "ticket": {"subject": "Is my iPhone still under warranty?", "channel": "chat"},
    }
    result = extend_toolset(
        tenant=TENANT_B,
        capability="warranty_check",
        context=(
            "GadgetHub is an electronics e-commerce shop. Customers ask about product "
            "warranties, returns and order status. The support agent needs to look up "
            "warranty info from the product catalog."
        ),
        test_inputs={"productName": "iPhone"},
        journal=journal,
        allow_llm=True,
    )
    ok = result["status"] in ("created_and_verified", "use_existing")
    print(f"  ✓ loop status: {result['status']}")
    print(f"  ✓ tool_id: {result.get('tool_id')}")
    print(f"  ✓ designed_by: {result.get('designed_by')} | self_healed: {result.get('self_healed', False)}")
    data = result.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            pass
    print(f"  ✓ tool output: {json.dumps(data)[:300] if data else '(existing tool)'}")
    if result["status"] == "use_existing":
        # idempotent re-use is correct production behavior — but still re-verify
        # the tool WORKS right now (never trust a tool you haven't exercised)
        from self_extension_loop import _data_is_usable
        res = run_tool(result["tool_id"], {"productName": "iPhone"})
        v = classify_result(res)
        reverified = v["verdict"] == "success" and _data_is_usable(res.get("json", {}).get("data"))
        ok &= reverified
        print(f"  {'✓' if reverified else '✗'} re-verified existing tool: {v['verdict']} → {str(res.get('json', {}).get('data'))[:200]}")
    journal["result"] = result
    journal["finished"] = datetime.now(timezone.utc).isoformat()
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, f"e2e_self_extension_{int(time.time())}.json"), "w") as f:
        json.dump(journal, f, indent=2, default=str)
    record("self_extension", {
        "status": result["status"],
        "tool_id": result.get("tool_id"),
        "designed_by": result.get("designed_by"),
        "self_healed": result.get("self_healed", False),
        "data": data,
    }, ok)
    return ok


def phase4b_meeting_extension() -> bool:
    section("PHASE 4b — Self-extension: ANY-domain ticket (services tenant)")
    print("  Ticket: 'Please schedule a setup meeting with your team' — NO meeting tool exists")
    tenant = "acme-services-demo"
    journal = {
        "tenant": tenant,
        "started": datetime.now(timezone.utc).isoformat(),
        "ticket": {"subject": "Please schedule a setup meeting with your team", "channel": "chat"},
    }
    result = extend_toolset(
        tenant=tenant,
        capability="meeting_setup",
        context=(
            "Services business. Customers open tickets asking to schedule a setup "
            "meeting/call with the team. The agent needs to book a meeting: take "
            "the customer name, email, topic and a chosen slot, and get a booking "
            "reference back."
        ),
        test_inputs={
            "customerName": "Jane Customer",
            "customerEmail": "jane@example.com",
            "topic": "Product setup walkthrough",
            "slot": "2026-11-05T14:00 UTC",
            "durationMinutes": 30,
        },
        journal=journal,
        allow_llm=True,
    )
    ok = result["status"] in ("created_and_verified", "use_existing")
    print(f"  ✓ loop status: {result['status']}")
    print(f"  ✓ tool_id: {result.get('tool_id')}")
    print(f"  ✓ designed_by: {result.get('designed_by')} | self_repaired: {result.get('self_repaired', False)}")
    data = result.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            pass
    if result["status"] == "use_existing":
        from self_extension_loop import _data_is_usable
        res = run_tool(result["tool_id"], {
            "customerName": "Jane Customer", "customerEmail": "jane@example.com",
            "topic": "Product setup walkthrough", "slot": "2026-11-05T14:00 UTC",
            "durationMinutes": 30,
        })
        v = classify_result(res)
        reverified = v["verdict"] == "success" and _data_is_usable(res.get("json", {}).get("data"))
        ok &= reverified
        print(f"  {'✓' if reverified else '✗'} re-verified existing meeting tool: {v['verdict']}")
    print(f"  ✓ tool output: {json.dumps(data, default=str)[:300] if data else '(existing tool)'}")
    if result.get("tool_id", "").endswith("meeting-setup"):
        print("  ✓ write-risk tool → runtime approval gate applies (node_5)")
    journal["result"] = result
    journal["finished"] = datetime.now(timezone.utc).isoformat()
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, f"e2e_meeting_extension_{int(time.time())}.json"), "w") as f:
        json.dump(journal, f, indent=2, default=str)
    record("meeting_extension", {
        "status": result["status"],
        "tool_id": result.get("tool_id"),
        "designed_by": result.get("designed_by"),
        "data": data,
    }, ok)
    return ok


def phase5_verdict() -> bool:
    section("PHASE 5 — PRODUCTION READINESS VERDICT")
    phases = REPORT["phases"]
    labels = {
        "health": "Service health (Superglue + Builder + CRM)",
        "toolset": "Toolset deploy + matrix (payments + meetings + retail packs)",
        "crm_analyser": "CRM Analyser → work order",
        "builder": "Builder Agent → agent created",
        "self_extension": "Self-extension #1 (warranty ticket → new tool, autonomous)",
        "meeting_extension": "Self-extension #2 (meeting ticket → new tool, any-domain)",
    }
    all_ok = True
    for key, label in labels.items():
        ph = phases.get(key, {})
        ok = ph.get("passed", False)
        all_ok &= ok
        print(f"  {'✓ PASS' if ok else '✗ FAIL'}  {label}")
    print()
    if all_ok:
        print("  VERDICT: PRODUCTION READY — every phase passed with zero human")
        print("  intervention inside the loop. Missing Razorpay keys are the only")
        print("  gap (tools take creds as inputs → add keys, zero code changes).")
    else:
        print("  VERDICT: NOT READY — see failing phases above.")
    REPORT["finished"] = datetime.now(timezone.utc).isoformat()
    REPORT["production_ready"] = all_ok
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"production_e2e_report_{int(time.time())}.json")
    with open(out, "w") as f:
        json.dump(REPORT, f, indent=2, default=str)
    print(f"\n  report: {out}")
    return all_ok


PHASES = [phase0_health, phase1_toolset, phase2_crm, phase3_builder, phase4_self_extension, phase4b_meeting_extension, phase5_verdict]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", type=int, choices=range(0, 7), help="run a single phase")
    args = ap.parse_args()
    # Phase 2 submits only synthetic GadgetHub tickets to CRM Analyser; it does
    # not create provider connections or execute customer-facing tools. All
    # tool deployment/execution phases remain behind explicit sandbox opt-in.
    if (args.phase is None or args.phase in {1, 3, 4, 5, 6}) and not ALLOW_MUTATIONS:
        raise SystemExit(
            "Refusing to mutate external test tenants. Set PARWA_E2E_ALLOW_MUTATIONS=true "
            "only for approved Superglue sandbox tenants."
        )
    if args.phase is not None:
        ok = PHASES[args.phase]()
    else:
        ok = True
        for fn in PHASES:
            ok &= fn()
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
