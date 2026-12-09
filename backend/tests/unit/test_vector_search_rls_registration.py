"""Regression tests for ad-hoc vector-search engine RLS registration."""
from __future__ import annotations

from types import SimpleNamespace
import importlib.util
from pathlib import Path
import sys
import types

import sqlalchemy

from app.core import db_rls


MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "app" / "shared" / "knowledge_base" / "vector_search.py"
)
for package_name in (
    "app.shared",
    "app.shared.knowledge_base",
):
    sys.modules.setdefault(package_name, types.ModuleType(package_name))
_spec = importlib.util.spec_from_file_location("vector_search_rls_test", MODULE_PATH)
assert _spec is not None and _spec.loader is not None
vector_search = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = vector_search
_spec.loader.exec_module(vector_search)


class FakeEngine:
    def __init__(self, dialect_name: str) -> None:
        self.dialect = SimpleNamespace(name=dialect_name)


def test_ad_hoc_vector_engine_registers_rls_hook_for_postgres(monkeypatch) -> None:
    engine = FakeEngine("postgresql")
    registered: list[object] = []
    monkeypatch.setattr(sqlalchemy, "create_engine", lambda _url: engine)
    monkeypatch.setattr(
        db_rls,
        "register_rls_hooks",
        lambda target: registered.append(target),
    )

    actual = vector_search._create_engine_with_rls("postgresql://user:pass@localhost/db")

    assert actual is engine
    assert registered == [engine]


def test_ad_hoc_vector_engine_does_not_register_postgres_hook_for_sqlite(monkeypatch) -> None:
    engine = FakeEngine("sqlite")
    registered: list[object] = []
    monkeypatch.setattr(sqlalchemy, "create_engine", lambda _url: engine)
    monkeypatch.setattr(
        db_rls,
        "register_rls_hooks",
        lambda target: registered.append(target),
    )

    actual = vector_search._create_engine_with_rls("sqlite:///:memory:")

    assert actual is engine
    assert registered == []
