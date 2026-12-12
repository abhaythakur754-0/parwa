"""Isolated Superglue-compatible OAuth stub used only by Browser Backend E2E."""

from __future__ import annotations

import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

HOST = "127.0.0.1"
PORT = int(os.environ.get("MOCK_SUPERGLUE_PORT", "10010"))
ADMIN_TOKEN = "browser-e2e-admin-token"
TENANT_TOKEN = "browser-e2e-tenant-service-key"
connections: dict[str, dict[str, dict]] = {}
oauth_states: dict[str, tuple[str, str]] = {}


class Handler(BaseHTTPRequestHandler):
    server_version = "PARWA-E2E-Superglue/1.0"

    def _json(self, status: int, payload: dict | list) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _html(self, status: int, content: str) -> None:
        body = content.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length) or b"{}")

    def _bearer(self) -> str:
        value = self.headers.get("Authorization", "")
        return value[7:] if value.startswith("Bearer ") else ""

    def _require_tenant(self) -> bool:
        if self._bearer() == TENANT_TOKEN:
            return True
        self._json(401, {"error": "unauthorized"})
        return False

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        if parsed.path == "/health":
            self._json(200, {"status": "ok"})
            return

        if parsed.path == "/mock/oauth/authorize":
            state = query.get("state", [""])[0]
            pending = oauth_states.pop(state, None)
            if not pending:
                self._html(400, "<h1>Authorization link expired</h1>")
                return
            token, system_id = pending
            connections.setdefault(token, {})[system_id] = {
                "id": f"e2e-{system_id}-connection",
                "systemId": system_id,
                "name": "PARWA Gmail Test Account",
                "url": "https://gmail.googleapis.com",
                "authentication": {"type": "oauth"},
                "credentialKeys": [{"key": "access_token", "hasValue": True}],
                "createdAt": "2026-12-01T00:00:00Z",
                "metadata": {},
            }
            self._html(
                200,
                "<!doctype html><html><body><h1>Google account authorized for PARWA test.</h1>"
                "<p>This is an isolated OAuth simulation, not a real Google account.</p></body></html>",
            )
            return

        if not self._require_tenant():
            return

        if parsed.path == "/sgapi/v1/oauth-apps":
            self._json(200, {"data": {"oauthApps": [{"id": "browser-e2e-google-oauth-app"}]}})
            return

        if parsed.path == "/sgapi/v1/connections":
            tenant_connections = connections.setdefault(self._bearer(), {})
            system_id = query.get("systemId", [None])[0]
            selected = (
                [tenant_connections[system_id]]
                if system_id in tenant_connections
                else []
            ) if system_id else list(tenant_connections.values())
            self._json(200, {"data": {"connections": selected}})
            return

        self._json(404, {"error": "not found", "path": parsed.path})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        body = self._body()

        if parsed.path == "/sgapi/v1/service-accounts":
            if self._bearer() != ADMIN_TOKEN:
                self._json(401, {"error": "unauthorized"})
                return
            self._json(201, {
                "data": {
                    "serviceAccount": {"id": "browser-e2e-tenant-service-account"},
                    "apiKey": TENANT_TOKEN,
                }
            })
            return

        if not self._require_tenant():
            return

        if parsed.path == "/sgapi/v1/oauth/exchanges":
            system_id = str(body.get("systemId") or "")
            state = secrets.token_urlsafe(24)
            oauth_states[state] = (self._bearer(), system_id)
            self._json(201, {
                "data": {
                    "authorizationUrl": f"http://127.0.0.1:{PORT}/mock/oauth/authorize?state={state}"
                }
            })
            return

        if parsed.path == "/sgapi/v1/connections":
            system_id = str(body.get("systemId") or "")
            connection = {
                "id": f"e2e-{system_id}-connection",
                "systemId": system_id,
                "name": body.get("name") or system_id,
                "url": body.get("url") or "",
                "authentication": body.get("authentication") or {"type": "api_key"},
                "credentialKeys": [
                    {"key": key, "hasValue": bool(value)}
                    for key, value in (body.get("credentials") or {}).items()
                ],
                "createdAt": "2026-12-01T00:00:00Z",
                "metadata": {},
            }
            connections.setdefault(self._bearer(), {})[system_id] = connection
            self._json(201, {"data": connection})
            return

        self._json(404, {"error": "not found", "path": parsed.path})

    def do_DELETE(self) -> None:
        if not self._require_tenant():
            return
        parsed = urlparse(self.path)
        connection_id = parsed.path.rsplit("/", 1)[-1]
        tenant_connections = connections.setdefault(self._bearer(), {})
        to_remove = next(
            (key for key, value in tenant_connections.items() if value.get("id") == connection_id),
            None,
        )
        if to_remove:
            del tenant_connections[to_remove]
            self.send_response(204)
            self.end_headers()
        else:
            self._json(404, {"error": "connection not found"})

    def log_message(self, fmt: str, *args) -> None:
        print("[mock-superglue] " + (fmt % args), flush=True)


if __name__ == "__main__":
    print(f"[mock-superglue] listening on http://{HOST}:{PORT}", flush=True)
    HTTPServer((HOST, PORT), Handler).serve_forever()
