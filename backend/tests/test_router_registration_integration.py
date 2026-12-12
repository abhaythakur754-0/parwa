"""
Integration Tests: 26 Previously Unregistered Routers

Validates that all 26 routers are registered in the FastAPI app
and their endpoints exist in the resolved OpenAPI route table.

Uses conftest.py's existing mock infrastructure.
"""

import pytest


def _get_app_routes():
    """Extract public HTTP operations from FastAPI's resolved OpenAPI schema.

    FastAPI 0.137+ keeps included routers as lazy route-tree nodes instead of
    flattening every APIRoute into app.routes. Iterating app.routes therefore
    misses almost every included endpoint. app.openapi() is the supported,
    version-independent API for resolving the complete public route tree,
    including nested routers and include-time prefixes.
    """
    from app.main import app

    http_methods = {
        "GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD", "TRACE"
    }
    routes = []
    for path, path_item in app.openapi().get("paths", {}).items():
        for method in path_item:
            method = method.upper()
            if method in http_methods and method not in ("HEAD", "OPTIONS"):
                routes.append((method, path))
    return routes


def _get_route_paths():
    """Return a set of all registered route paths."""
    return {path for _, path in _get_app_routes()}


# ═══════════════════════════════════════════════════════════════════
# Test: All 26 newly registered router prefixes exist
# ═══════════════════════════════════════════════════════════════════

class TestNewlyRegisteredRoutes:
    """Verify routes from all 26 previously dead routers exist."""

    # (search_term, description)
    ROUTE_CHECKS = [
        ("billing", "Billing CRUD"),
        ("billing/razorpay/webhook", "Razorpay billing webhook"),
        ("notification", "Notifications"),
        ("customer", "Customers"),
        ("sla", "SLA policies"),
        ("channel", "Channels"),
        ("identity", "Identity resolution"),
        ("custom-field", "Custom fields"),
        ("trigger", "Triggers"),
        ("escalate", "Ticket lifecycle - escalate"),
        ("reopen", "Ticket lifecycle - reopen"),
        ("messages", "Ticket messages"),
        ("notes", "Ticket notes"),
        ("bulk", "Ticket bulk actions"),
        ("merge", "Ticket merge"),
        ("collision", "Collision detection"),
        ("incident", "Incidents"),
        ("spam", "Spam moderation"),
        ("assignment", "Ticket assignment"),
        ("classification", "Classification"),
        ("signal", "Signal extraction"),
        ("rag", "RAG retrieval"),
        ("response", "Response generation"),
        ("brand-voice", "Brand voice"),
        ("migration", "Migration"),
        ("template", "Ticket templates"),
        ("timeline", "Ticket timeline"),
    ]

    @pytest.mark.parametrize(
        "search_term,description",
        ROUTE_CHECKS,
        ids=[d for _, d in ROUTE_CHECKS],
    )
    def test_route_exists(self, search_term, description):
        """Each route from previously dead routers should now exist."""
        paths = _get_route_paths()
        found = any(search_term in p for p in paths)
        assert found, (
            f"{description} route (containing '{search_term}') not found in app. "
            f"Available paths with similar terms: "
            f"{[p for p in paths if search_term[:4] in p][:5]}"
        )


# ═══════════════════════════════════════════════════════════════════
# Test: Route count
# ═══════════════════════════════════════════════════════════════════

class TestRouteCount:
    def test_minimum_total_routes(self):
        """After registration, should have significantly more routes."""
        routes = _get_app_routes()
        assert len(routes) >= 100, (
            f"Expected at least 100 routes, got {len(routes)}"
        )

    def test_custom_connector_create_operation_is_in_openapi(self):
        """The custom connector create operation must be publicly registered."""
        routes = _get_app_routes()
        assert ("POST", "/api/integrations/custom/connector") in routes


# ═══════════════════════════════════════════════════════════════════
# Test: Core routes still work
# ═══════════════════════════════════════════════════════════════════

class TestCoreRoutesUnchanged:
    """Verify adding new routers didn't break existing routes."""

    CORE_ROUTES = [
        ("auth", "Authentication"),
        ("health", "Health check"),
        ("mfa", "MFA"),
        ("jarvis", "Jarvis"),
        ("webhook", "Webhooks"),
        ("pricing", "Pricing"),
        ("onboarding", "Onboarding"),
        ("knowledge", "Knowledge base"),
    ]

    @pytest.mark.parametrize(
        "search_term,description",
        CORE_ROUTES,
        ids=[d for _, d in CORE_ROUTES],
    )
    def test_core_route_exists(self, search_term, description):
        """Core routes should still be accessible."""
        paths = _get_route_paths()
        found = any(search_term in p for p in paths)
        assert found, f"Core {description} route not found"


# ═══════════════════════════════════════════════════════════════════
# Test: All router variables accessible from main module
# ═══════════════════════════════════════════════════════════════════

class TestMainModuleRouterVars:
    """Verify main.py exports all 29 router variables."""

    EXPECTED_VARS = [
        "billing_router",
        "billing_razorpay_router",
        "notifications_router",
        "customers_router",
        "sla_router",
        "channels_router",
        "identity_router",
        "custom_fields_router",
        "triggers_router",
        "ticket_lifecycle_router",
        "incident_router",
        "spam_router",
        "ticket_messages_router",
        "ticket_notes_router",
        "ticket_bulk_router",
        "ticket_merge_router",
        "ticket_search_router",
        "ticket_timeline_router",
        "ticket_assignment_router",
        "assignment_rules_router",
        "ticket_classification_router",
        "ticket_templates_router",
        "collisions_router",
        "classification_router",
        "signals_router",
        "ai_classification_router",
        "ai_signals_router",
        "rag_router",
        "response_api_router",
    ]

    @pytest.mark.parametrize(
        "router_var",
        EXPECTED_VARS,
        ids=EXPECTED_VARS,
    )
    def test_router_var_accessible(self, router_var):
        """Each router variable should be accessible from main module."""
        import app.main as main_module
        assert hasattr(main_module, router_var), (
            f"main.py does not expose {router_var}"
        )
