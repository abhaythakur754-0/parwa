"""Regression tests for user-scoped Jarvis queue enqueueing."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]

_INTEGRATION_SCRIPT = r'''
import asyncio
import importlib
import sys
import types
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Import this API module without initializing unrelated app.api routes.
api_package = types.ModuleType("app.api")
api_package.__path__ = ["app/api"]
sys.modules["app.api"] = api_package
deps = types.ModuleType("app.api.deps")
deps.get_current_user = lambda: None
sys.modules["app.api.deps"] = deps

import database.models  # noqa: F401 — register ORM relationships
from database.base import Base
from database.models.jarvis import JarvisMessageQueue, JarvisSession
from fastapi import HTTPException

queue_api = importlib.import_module("app.api.jarvis_queue")
engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
Base.metadata.create_all(
    bind=engine, tables=[JarvisSession.__table__, JarvisMessageQueue.__table__]
)
Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
db = Session()
db.add_all([
    JarvisSession(id="session-a", user_id="user-a", company_id="company-a"),
    JarvisSession(id="session-b", user_id="user-b", company_id="company-b"),
])
db.add(JarvisMessageQueue(
    id="existing-pending",
    user_id="user-b",
    session_id="session-b",
    message_content="existing work",
    status="pending",
    queue_position=1,
))
db.commit()
user_a = SimpleNamespace(id="user-a", company_id="company-a")

def reject_unowned_session(session_id):
    try:
        asyncio.run(queue_api.enqueue_message(
            queue_api.QueueMessageRequest(session_id=session_id, content="must not enqueue"),
            user_a,
            db,
        ))
    except HTTPException as exc:
        assert exc.status_code == 404, exc.status_code
        assert exc.detail == "Session not found", exc.detail
    else:
        raise AssertionError(f"session {session_id!r} was enqueued without ownership")

# A foreign session and a nonexistent session must both fail generically.
# Neither attempt may add work to or otherwise perturb the shared queue.
reject_unowned_session("session-b")
reject_unowned_session("does-not-exist")
assert db.query(JarvisMessageQueue).count() == 1
assert db.query(JarvisMessageQueue).filter(
    JarvisMessageQueue.status == "pending"
).count() == 1

# A user's own session remains enqueueable, and the inserted row keeps the
# authenticated user/company identity.
response = asyncio.run(queue_api.enqueue_message(
    queue_api.QueueMessageRequest(session_id="session-a", content="hello"),
    user_a,
    db,
))
assert response.status == "pending"
assert response.queue_position == 2
row = db.query(JarvisMessageQueue).filter(
    JarvisMessageQueue.id == response.message_id
).one()
assert row.user_id == "user-a"
assert row.company_id == "company-a"
assert row.session_id == "session-a"
assert row.message_content == "hello"
assert db.query(JarvisMessageQueue).count() == 2
print("Jarvis queue session ownership checks passed")

db.close()
engine.dispose()
'''


def test_enqueue_requires_an_authenticated_users_jarvis_session():
    env = dict(os.environ)
    env.update({
        "ENVIRONMENT": "test",
        "DATABASE_URL": "sqlite:///:memory:",
        "SECRET_KEY": "test-secret-key-for-testing-only-32chars",
        "JWT_SECRET_KEY": "test-jwt-secret-key-for-testing-only-32chars",
        "DATA_ENCRYPTION_KEY": "12345678901234567890123456789012",
    })
    result = subprocess.run(
        [sys.executable, "-c", _INTEGRATION_SCRIPT],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, (
        f"Jarvis queue ownership regression failed\n"
        f"stdout:\n{result.stdout[-2000:]}\n"
        f"stderr:\n{result.stderr[-4000:]}"
    )
    assert "Jarvis queue session ownership checks passed" in result.stdout
