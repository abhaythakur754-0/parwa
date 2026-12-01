"""SSRF-safe outbound HTTPS for user-configured integration destinations.

Destinations are DNS-checked and connections are pinned to the checked IP.
Redirects and ambient proxy settings are deliberately not followed.
"""
import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlsplit


_BLOCKED_HOSTS = {
    "localhost",
    "metadata",
    "metadata.google.internal",
}


def _resolve_public_destination(value: str, allowed_ports=None):
    """Parse a public HTTPS destination and return its vetted IP addresses."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("HTTPS URL is required")
    if any(ord(char) < 32 or ord(char) == 127 for char in value) or "\\" in value:
        raise ValueError("HTTPS URL contains invalid characters")

    try:
        parsed = urlsplit(value.strip())
    except ValueError as exc:
        raise ValueError("HTTPS URL is malformed") from exc
    if parsed.scheme.lower() != "https":
        raise ValueError("Webhook URL must use HTTPS")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Webhook URL must have a valid host and no embedded credentials")
    if parsed.fragment:
        raise ValueError("Webhook URL must not contain a fragment")

    host = parsed.hostname.rstrip(".").lower()
    if (
        host in _BLOCKED_HOSTS
        or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa"))
    ):
        raise ValueError("Webhook URL host is not publicly routable")

    try:
        port = parsed.port if parsed.port is not None else 443
        if not 1 <= port <= 65535:
            raise ValueError("Webhook URL has an invalid port")
    except ValueError as exc:
        raise ValueError("HTTPS URL has an invalid port") from exc
    if allowed_ports is not None and port not in set(allowed_ports):
        raise ValueError("HTTPS URL port is not allowed")

    try:
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            resolved = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = [
                ipaddress.ip_address(item[4][0].split("%", 1)[0])
                for item in resolved
            ]
    except (OSError, ValueError) as exc:
        raise ValueError("Webhook URL host could not be safely resolved") from exc

    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Webhook URL must resolve only to public IP addresses")

    # Bound connection attempts even if a hostname publishes many A/AAAA
    # records. Every returned address was checked before this cap is applied.
    addresses = list(dict.fromkeys(addresses))[:8]
    return parsed, host, port, addresses


def validate_public_https_url(value: str, allowed_ports=None) -> str:
    """Return a normalized public HTTPS URL or raise ValueError."""
    parsed, _host, _port, _addresses = _resolve_public_destination(value, allowed_ports)
    return parsed.geturl()


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection pinned to an already-vetted IP, retaining hostname TLS."""

    def __init__(self, host: str, port: int, address: str, timeout: float):
        super().__init__(
            host,
            port=port,
            timeout=timeout,
            context=ssl.create_default_context(),
        )
        self._pinned_address = address

    def connect(self) -> None:
        # Connect directly to the vetted IP (no second DNS lookup), but retain
        # the original hostname for SNI and certificate hostname validation.
        raw_socket = socket.create_connection(
            (self._pinned_address, self.port),
            self.timeout,
        )
        try:
            self.sock = self._context.wrap_socket(
                raw_socket,
                server_hostname=self.host,
            )
        except Exception:
            raw_socket.close()
            raise


def request_public_https_url(
    method: str,
    value: str,
    headers: dict[str, str] | None = None,
    payload: str | bytes | None = None,
    timeout: float = 10.0,
    max_response_bytes: int = 1_048_576,
    allowed_ports=(443,),
) -> tuple[int, dict[str, str], str]:
    """Make one pinned HTTPS request to a public destination.

    DNS answers are checked immediately before connecting and each socket
    connects to the exact checked IP. TLS verification still uses the original
    hostname. Redirects, proxy environment variables and unsafe ports are not
    followed. Response bodies are bounded before being returned.
    """
    method = method.upper()
    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"}:
        raise ValueError("HTTP method is not allowed")
    if max_response_bytes < 1:
        raise ValueError("Response limit must be positive")

    parsed, host, port, addresses = _resolve_public_destination(value, allowed_ports)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    host_header = f"[{host}]" if ":" in host else host
    if port != 443:
        host_header = f"{host_header}:{port}"

    blocked_headers = {
        "host", "connection", "proxy-connection", "proxy-authorization",
        "content-length", "transfer-encoding", "upgrade",
    }
    request_headers = {
        name: value for name, value in (headers or {}).items()
        if name.lower() not in blocked_headers
    }
    request_headers["Host"] = host_header
    request_headers["Connection"] = "close"
    request_headers["Accept-Encoding"] = "identity"

    body = payload.encode("utf-8") if isinstance(payload, str) else payload
    last_error = None
    for address in addresses:
        connection = _PinnedHTTPSConnection(
            host=host,
            port=port,
            address=str(address),
            timeout=timeout,
        )
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            response_body = response.read(max_response_bytes + 1)
            if len(response_body) > max_response_bytes:
                raise ValueError("HTTPS response exceeded the configured size limit")
            response_headers = (
                {name.lower(): value for name, value in response.getheaders()}
                if hasattr(response, "getheaders") else {}
            )
            return (
                response.status,
                response_headers,
                response_body.decode("utf-8", errors="replace"),
            )
        except ValueError:
            raise
        except Exception as exc:
            last_error = exc
        finally:
            connection.close()

    raise RuntimeError("HTTPS destination connection failed") from last_error



# SMTP credential probes use the same public-destination policy as HTTPS
# integrations, with the socket pinned to the validated DNS address.
_SMTP_ALLOWED_PORTS = {25, 465, 587, 2525}


def _resolve_public_smtp_destination(host: str, port: int) -> tuple[str, str]:
    if not isinstance(host, str) or not host.strip():
        raise ValueError("SMTP host is required")
    host = host.strip().strip("[]").rstrip(".").lower()
    if any(ord(char) < 32 or ord(char) == 127 for char in host) or "\\" in host:
        raise ValueError("SMTP host contains invalid characters")
    if (
        host in _BLOCKED_HOSTS
        or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa"))
    ):
        raise ValueError("SMTP host is not publicly routable")
    if port not in _SMTP_ALLOWED_PORTS:
        raise ValueError("SMTP port must be one of 25, 465, 587, or 2525")

    try:
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            resolved = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = [
                ipaddress.ip_address(item[4][0].split("%", 1)[0])
                for item in resolved
            ]
    except (OSError, ValueError) as exc:
        raise ValueError("SMTP host could not be safely resolved") from exc

    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("SMTP host must resolve only to public IP addresses")
    return host, str(addresses[0])


def verify_public_smtp_login(
    host: str,
    port: int,
    username: str,
    password: str,
    use_tls: bool = True,
    timeout: float = 10.0,
) -> None:
    """Verify SMTP login over TLS without sending email or resolving twice."""
    import smtplib

    if not username or not password:
        raise ValueError("SMTP username and password are required")
    if not use_tls:
        raise ValueError("TLS is required for SMTP credential verification")

    host, address = _resolve_public_smtp_destination(host, int(port))
    context = ssl.create_default_context()

    class _PinnedSMTP(smtplib.SMTP):
        def __init__(self):
            self._pinned_address = address
            super().__init__(host=host, port=int(port), timeout=timeout)

        def _get_socket(self, _host, target_port, target_timeout):
            return socket.create_connection(
                (self._pinned_address, target_port),
                target_timeout,
            )

    class _PinnedSMTPSSL(smtplib.SMTP_SSL):
        def __init__(self):
            self._pinned_address = address
            self._pinned_context = context
            super().__init__(
                host=host,
                port=int(port),
                timeout=timeout,
                context=context,
            )

        def _get_socket(self, _host, target_port, target_timeout):
            raw_socket = socket.create_connection(
                (self._pinned_address, target_port),
                target_timeout,
            )
            try:
                return self._pinned_context.wrap_socket(
                    raw_socket,
                    server_hostname=host,
                )
            except Exception:
                raw_socket.close()
                raise

    if int(port) == 465:
        with _PinnedSMTPSSL() as server:
            server.ehlo()
            server.login(username, password)
        return

    with _PinnedSMTP() as server:
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()
        server.login(username, password)


def post_public_https_url(
    value: str,
    payload: str,
    headers: dict[str, str],
    timeout: float = 10.0,
) -> tuple[int, str]:
    """POST to a public HTTPS URL using the existing webhook interface."""
    status, _response_headers, response_body = request_public_https_url(
        "POST",
        value,
        headers=headers,
        payload=payload,
        timeout=timeout,
        max_response_bytes=65536,
        allowed_ports=None,
    )
    return status, response_body
