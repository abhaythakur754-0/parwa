"""Regression tests for tenant-scoped ticket lookups in the dispatcher."""

import ast
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
DISPATCHER = BACKEND_ROOT / "app" / "services" / "pipeline_dispatcher.py"


def _is_comparison(node: ast.AST, left: str, right: str) -> bool:
    return (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], ast.Eq)
        and ast.unparse(node.left) == left
        and len(node.comparators) == 1
        and ast.unparse(node.comparators[0]) == right
    )


def test_every_ticket_id_lookup_also_filters_by_company_id():
    """A ticket UUID alone must never authorize a dispatcher ticket lookup.

    This catches accidental removal of the tenant predicate from worker,
    CRM-persistence, awareness, and review paths.
    """
    tree = ast.parse(DISPATCHER.read_text())
    ticket_id_queries = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Attribute) or node.func.attr != "filter":
            continue

        has_ticket_id = any(
            _is_comparison(arg, "Ticket.id", "ticket_id") for arg in node.args
        )
        if not has_ticket_id:
            continue

        has_company_id = any(
            _is_comparison(arg, "Ticket.company_id", "company_id")
            for arg in node.args
        )
        ticket_id_queries.append((node.lineno, has_company_id))

    assert ticket_id_queries, "Expected to find ticket-by-ID lookups"
    unscoped = [line for line, scoped in ticket_id_queries if not scoped]
    assert not unscoped, (
        "Ticket-by-ID queries must also constrain Ticket.company_id; "
        f"unscoped query lines: {unscoped}"
    )


def test_crm_metadata_persistence_receives_the_trusted_company_id():
    """CRM metadata writes must preserve the tenant from their caller."""
    tree = ast.parse(DISPATCHER.read_text())
    function = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_persist_crm_status_to_metadata"
    )
    parameter_names = {arg.arg for arg in function.args.args}
    assert "company_id" in parameter_names, (
        "CRM metadata persistence must accept the trusted company_id"
    )

    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_persist_crm_status_to_metadata"
    ]
    assert len(calls) == 3, f"Expected 3 CRM metadata persistence calls, got {len(calls)}"
    missing = [
        node.lineno for node in calls
        if not any(
            keyword.arg == "company_id"
            and isinstance(keyword.value, ast.Name)
            and keyword.value.id == "company_id"
            for keyword in node.keywords
        )
    ]
    assert not missing, f"CRM metadata callsites missing company_id: {missing}"


_SQLITE_TENANT_MISMATCH_SCRIPT = r'''
import json
import logging
import sys
import types

# Keep this focused integration check runnable in minimal CI containers.
try:
    import structlog  # noqa: F401
except ImportError:
    shim = types.ModuleType("structlog")
    shim.get_logger = lambda name: logging.getLogger(name)
    sys.modules["structlog"] = shim

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from database.models.core import Company
from database.models.onboarding import KnowledgeDocument
from database.models.tickets import Ticket

engine = create_engine("sqlite:///:memory:")
for model in (Company, Ticket, KnowledgeDocument):
    model.__table__.create(engine, checkfirst=True)
maker = sessionmaker(bind=engine)
owner = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
other = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"

with maker() as db:
    db.add(Ticket(
        id="ticket-owned-by-a", company_id=owner, channel="chat",
        status="open", subject="Order status", metadata_json="{}",
    ))
    db.add(KnowledgeDocument(company_id=other, filename="other-tenant-faq.pdf"))
    db.commit()

import database.base as database_base
database_base.SessionLocal = maker
from app.services.pipeline_dispatcher import (
    _check_tenant_awareness,
    _mark_ticket_for_review,
    _persist_crm_status_to_metadata,
)

awareness = _check_tenant_awareness("ticket-owned-by-a", other)
_mark_ticket_for_review("ticket-owned-by-a", other, "must not cross tenants")
with maker() as db:
    _persist_crm_status_to_metadata(
        db=db,
        ticket_id="ticket-owned-by-a",
        company_id=other,
        crm_provider="hubspot",
        crm_ticket_id="foreign-crm-ticket",
        crm_create_status="success",
        crm_push_status="success",
    )

with maker() as db:
    ticket = db.query(Ticket).filter(Ticket.id == "ticket-owned-by-a").one()
    print(json.dumps({
        "awareness": awareness,
        "ticket_status": ticket.status,
        "ticket_metadata": json.loads(ticket.metadata_json or "{}"),
    }))
'''


def test_worker_helpers_do_not_read_or_mutate_another_tenants_ticket():
    """A wrong tenant ID must not expose or change another tenant's ticket."""
    import json
    import os
    import subprocess
    import sys

    env = dict(os.environ)
    env["ENVIRONMENT"] = "test"
    env["DATABASE_URL"] = "sqlite:///:memory:"
    result = subprocess.run(
        [sys.executable, "-c", _SQLITE_TENANT_MISMATCH_SCRIPT],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"SQLite tenant test failed:
{result.stderr}"
    data = json.loads(result.stdout.strip().splitlines()[-1])
    assert data["awareness"]["can_solve"] is False
    assert data["awareness"]["reason"] == "ticket not found"
    assert data["ticket_status"] == "open"
    assert data["ticket_metadata"] == {}
