"""Authenticated health checks for customer-defined provider integrations."""

from __future__ import annotations

import base64
import re
from typing import Any, Dict
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def verify_custom_provider_credentials(
    test_url: str,
    auth_type: str,
    credentials: Dict[str, Any],
) -> Dict[str, Any]:
    """Verify credentials against a provider-specific public HTTPS identity endpoint."""
    request_url = str(test_url or "").strip()
    if not request_url.lower().startswith("https://"):
        return {"success": False, "message": "A provider-specific HTTPS test endpoint is required"}

    values = credentials or {}
    auth_type = str(auth_type or "").lower()
    headers: Dict[str, str] = {"Accept": "application/json"}
    if auth_type in {"bearer", "api_key"}:
        token = values.get("access_token") or values.get("api_key") or values.get("token") or values.get("api_token")
        if not token:
            return {"success": False, "message": "The provider access token is missing"}
        headers["Authorization"] = f"Bearer {token}"
    elif auth_type == "api_key_header":
        token = values.get("api_key") or values.get("token")
        header_name = str(values.get("header_name") or "X-API-Key").strip()
        if not token or not re.fullmatch(r"[A-Za-z0-9-]{1,100}", header_name):
            return {"success": False, "message": "A valid API key and HTTP header name are required"}
        headers[header_name] = str(token)
    elif auth_type == "api_key_query":
        token = values.get("api_key") or values.get("token")
        parameter = str(values.get("param_name") or "api_key").strip()
        if not token or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", parameter):
            return {"success": False, "message": "A valid API key and query parameter name are required"}
        parsed = urlsplit(request_url)
        query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True) if key != parameter]
        query.append((parameter, str(token)))
        request_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ""))
    elif auth_type == "basic_auth":
        username = str(values.get("username") or "")
        password = str(values.get("password") or "")
        if not username or not password:
            return {"success": False, "message": "The provider username or password is missing"}
        headers["Authorization"] = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()
    else:
        return {"success": False, "message": "This custom authentication method cannot be verified yet"}

    try:
        from app.security.outbound_url import request_public_https_url

        status_code, _response_headers, _response_body = request_public_https_url(
            "GET", request_url, headers=headers, timeout=10.0, max_response_bytes=4096
        )
    except Exception as exc:
        # Never echo the request URL or credentials into a customer-visible error.
        return {
            "success": False,
            "message": f"Provider endpoint could not be reached ({type(exc).__name__})",
        }

    success = status_code == 200
    return {
        "success": success,
        "status_code": status_code,
        "message": "Custom provider authentication verified against its test endpoint" if success
        else f"Custom provider test endpoint returned HTTP {status_code}",
    }