"""Create an isolated, authenticated tenant for the browser E2E workflow."""

import sys
import uuid
from pathlib import Path

# Running this file directly sets sys.path[0] to backend/scripts.
# Add the backend root so the same app package imports as the server process.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.jwt_auth import create_access_token
from database.base import SessionLocal
from database.models.core import Company, User


company_id = str(uuid.uuid4())
user_id = str(uuid.uuid4())
email = "browser-e2e-owner@parwa.test"

db = SessionLocal()
try:
    company = Company(
        id=company_id,
        name="PARWA Browser E2E",
        industry="saas",
        subscription_tier="growth",
        mode="shadow",
    )
    user = User(
        id=user_id,
        company_id=company_id,
        email=email,
        password_hash="unused-browser-e2e-password-hash",
        full_name="PARWA Browser E2E Owner",
        role="owner",
        is_active=True,
        is_verified=True,
    )
    db.add(company)
    db.add(user)
    db.commit()
finally:
    db.close()

token = create_access_token(
    user_id=user_id,
    company_id=company_id,
    email=email,
    role="owner",
    plan="growth",
)

print("E2E_ACCESS_TOKEN=" + token)
print(
    "E2E_USER_JSON="
    + '{"id":"'
    + user_id
    + '","email":"'
    + email
    + '","full_name":"PARWA Browser E2E Owner","role":"owner","is_active":true,"is_verified":true,"company_id":"'
    + company_id
    + '"}'
)
