"""Webhook delivery of notifications (ADR-046, ADR-048).

Only the standard library is used. The target host is resolved once, every resolved address is
checked against the SSRF rules, and the connection goes to the checked address while the Host
header and the TLS server name keep the original host name, so a DNS answer that changes between
the check and the connection (DNS rebinding) cannot redirect the request. Redirects are not
followed: http.client does not follow them and a 3xx response is a failed delivery.
"""

import hashlib
import hmac
import http.client
import ipaddress
import json
import socket
import ssl
import time
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import SplitResult, urlsplit

from source_db import UserFacingError

TIMEOUT_SECONDS = 5
MAX_RESPONSE_BYTES = 1024
SIGNATURE_HEADER = "X-DQM-Signature"
USER_AGENT = "DataQualityMonitor-Webhook/1.0"
ALLOWED_SCHEMES = {"http", "https"}
TEST_MESSAGE = "Wiadomość testowa z Data Quality Monitor. Kanał webhook działa."
PRIVATE_TARGET_MESSAGE = (
    "Adres odbiorcy wskazuje sieć lokalną, prywatną lub zarezerwowaną, a takie adresy są "
    "zablokowane (ochrona przed SSRF)."
)


class WebhookUrlError(UserFacingError):
    """The address is not allowed as a webhook target; a permanent condition."""


class WebhookResolveError(UserFacingError):
    """The host name could not be resolved; may be temporary."""


@dataclass(frozen=True)
class WebhookTarget:
    scheme: str
    host: str
    port: int
    path: str
    addresses: tuple[str, ...]


@dataclass(frozen=True)
class SendResult:
    ok: bool
    retryable: bool
    message: str
    status_code: int | None = None
    duration_ms: int | None = None


def parse_webhook_url(url: str) -> SplitResult:
    """Checks the address format; raises WebhookUrlError with a Polish message."""
    parts = urlsplit(url.strip())
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise WebhookUrlError("Adres webhooka musi zaczynać się od http:// lub https://.")
    if not parts.hostname:
        raise WebhookUrlError("Adres webhooka musi zawierać nazwę hosta.")
    if parts.username is not None or parts.password is not None:
        raise WebhookUrlError(
            "Adres webhooka nie może zawierać danych logowania; do uwierzytelnienia służy "
            "podpis X-DQM-Signature."
        )
    try:
        _ = parts.port
    except ValueError:
        raise WebhookUrlError("Adres webhooka zawiera nieprawidłowy numer portu.") from None
    return parts


def default_port(scheme: str) -> int:
    return 443 if scheme == "https" else 80


def mask_webhook_url(url: str) -> str:
    """Scheme and host only: the path and query may carry tokens of the receiving service."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme.lower()}://{host}{port}"


NAT64_NETWORKS = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
)
MAX_ADDRESSES = 3


def is_public_address(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    # NAT64 prefixes embed an IPv4 address that a translator reaches on the operator's network,
    # so they are rejected whatever address they embed.
    if any(ip in network for network in NAT64_NETWORKS):
        return False
    # is_global excludes loopback, private, link-local, reserved, unspecified and 100.64.0.0/10.
    return ip.is_global and not ip.is_multicast


def resolve_target(url: str, allow_private: bool) -> WebhookTarget:
    parts = parse_webhook_url(url)
    scheme = parts.scheme.lower()
    port = parts.port or default_port(scheme)
    try:
        infos = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise WebhookResolveError("Nie można rozwiązać nazwy hosta odbiorcy.") from None
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not addresses:
        raise WebhookResolveError("Nie można rozwiązać nazwy hosta odbiorcy.")
    # Every address is checked: a name resolving to one public and one private address is
    # rejected, because the connection could use either of them.
    if not allow_private and not all(is_public_address(address) for address in addresses):
        raise WebhookUrlError(PRIVATE_TARGET_MESSAGE)
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    return WebhookTarget(scheme, parts.hostname, port, path, tuple(addresses[:MAX_ADDRESSES]))


def validate_webhook_url(url: str, allow_private: bool) -> None:
    resolve_target(url, allow_private)


def sign(body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def iso_utc(value: datetime) -> str:
    # Stored timestamps are naive UTC (models.utc_now).
    return value.replace(microsecond=0).isoformat() + "Z"


def build_payload(notification, app_base_url: str, sent_at: datetime) -> dict:
    """Metadata and numbers only; the message holds percentages, never source values."""
    rule = notification.rule
    return {
        "event_id": notification.id,
        "kind": notification.kind.value,
        "test": False,
        "created_at": iso_utc(notification.created_at),
        "sent_at": iso_utc(sent_at),
        "database": {"id": notification.database.id, "name": notification.database.name},
        "rule": {"id": rule.id, "name": rule.name} if rule is not None else None,
        "message": notification.message,
        "url": f"{app_base_url.rstrip('/')}/notifications",
    }


def build_test_payload(database, app_base_url: str, sent_at: datetime) -> dict:
    return {
        "event_id": None,
        "kind": "test",
        "test": True,
        "created_at": iso_utc(sent_at),
        "sent_at": iso_utc(sent_at),
        "database": {"id": database.id, "name": database.name},
        "rule": None,
        "message": TEST_MESSAGE,
        "url": f"{app_base_url.rstrip('/')}/notifications",
    }


def encode_payload(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def connect_to_first(addresses: tuple[str, ...], port: int, timeout: float) -> socket.socket:
    """Tries the checked addresses in order and raises the last error when none accepts."""
    last_error: OSError | None = None
    for address in addresses:
        try:
            return socket.create_connection((address, port), timeout)
        except OSError as error:
            last_error = error
    raise last_error


class PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, addresses: tuple[str, ...], timeout: float):
        super().__init__(host, port, timeout=timeout)
        self.pinned_addresses = addresses

    def connect(self) -> None:
        self.sock = connect_to_first(self.pinned_addresses, self.port, self.timeout)


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, addresses: tuple[str, ...], timeout: float):
        self.tls_context = ssl.create_default_context()
        super().__init__(host, port, timeout=timeout, context=self.tls_context)
        self.pinned_addresses = addresses

    def connect(self) -> None:
        raw = connect_to_first(self.pinned_addresses, self.port, self.timeout)
        # The certificate is verified against the host name, not the pinned address.
        self.sock = self.tls_context.wrap_socket(raw, server_hostname=self.host)


def classify_status(status: int) -> SendResult:
    if 200 <= status < 300:
        return SendResult(True, False, f"Odbiorca przyjął wiadomość (HTTP {status}).", status)
    if 300 <= status < 400:
        return SendResult(
            False,
            False,
            f"Odbiorca zwrócił przekierowanie (HTTP {status}); przekierowania nie są obsługiwane.",
            status,
        )
    if status in (408, 429) or status >= 500:
        return SendResult(False, True, f"Odbiorca zwrócił kod HTTP {status}.", status)
    return SendResult(False, False, f"Odbiorca odrzucił wiadomość (HTTP {status}).", status)


def send_webhook(
    url: str, secret: str, body: bytes, headers: dict[str, str], allow_private: bool
) -> SendResult:
    started = time.perf_counter()
    try:
        target = resolve_target(url, allow_private)
    except WebhookUrlError as error:
        return SendResult(False, False, str(error))
    except WebhookResolveError as error:
        return SendResult(False, True, str(error))

    connection_class = PinnedHTTPSConnection if target.scheme == "https" else PinnedHTTPConnection
    connection = connection_class(target.host, target.port, target.addresses, TIMEOUT_SECONDS)
    request_headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": USER_AGENT,
        SIGNATURE_HEADER: sign(body, secret),
        **headers,
    }
    try:
        connection.request("POST", target.path, body=body, headers=request_headers)
        response = connection.getresponse()
        # The body is not stored; reading a little lets the server finish the exchange.
        response.read(MAX_RESPONSE_BYTES)
        result = classify_status(response.status)
    except TimeoutError:
        result = SendResult(
            False, True, f"Odbiorca nie odpowiedział w limicie czasu ({TIMEOUT_SECONDS} s)."
        )
    except ssl.SSLError:
        result = SendResult(
            False, False, "Błąd TLS połączenia z odbiorcą (np. nieprawidłowy certyfikat)."
        )
    except (OSError, http.client.HTTPException):
        result = SendResult(False, True, "Nie można połączyć się z odbiorcą.")
    finally:
        connection.close()
    duration_ms = round((time.perf_counter() - started) * 1000)
    return SendResult(result.ok, result.retryable, result.message, result.status_code, duration_ms)
