"""Local webhook receiver for manual checks of notification delivery (Phase 4, step K1).

Prints the headers and body of every request, verifies X-DQM-Signature (HMAC-SHA256 of the raw
body, format "sha256=<hex>", ADR-048) and answers with the status code and delay given at start.
The signature is computed here independently of backend/webhooks.py, so a mismatch between the
documented format and the implementation shows up as an invalid signature.

Standard library only. Example:
    python evaluation/webhook_receiver.py --port 8099 --status 500 --delay 0
The secret is read with getpass unless --secret is given.
"""

import argparse
import getpass
import hashlib
import hmac
import json
import sys
import threading
import time
from collections import Counter
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SIGNATURE_HEADER = "X-DQM-Signature"
DELIVERY_HEADER = "X-DQM-Delivery"
MAX_BODY_BYTES = 1024 * 1024


def expected_signature(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def check_signature(body: bytes, header: str | None, secret: str) -> str:
    if header is None:
        return "MISSING"
    return "VALID" if hmac.compare_digest(header, expected_signature(body, secret)) else "INVALID"


def format_body(body: bytes) -> str:
    try:
        return json.dumps(json.loads(body), ensure_ascii=False, indent=2)
    except (UnicodeDecodeError, ValueError):
        return repr(body)


def make_handler(secret: str, status: int, delay: float, location: str | None):
    lock = threading.Lock()
    counters = {"requests": 0}
    attempts_per_delivery: Counter[str] = Counter()

    class WebhookHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(min(length, MAX_BODY_BYTES))
            signature = check_signature(body, self.headers.get(SIGNATURE_HEADER), secret)
            delivery = self.headers.get(DELIVERY_HEADER, "-")
            with lock:
                counters["requests"] += 1
                attempts_per_delivery[delivery] += 1
                number = counters["requests"]
                attempt = attempts_per_delivery[delivery]
                lines = [
                    "=" * 72,
                    f"#{number} {datetime.now().isoformat(timespec='seconds')} "
                    f"{self.command} {self.path} from {self.client_address[0]}",
                    f"delivery={delivery} attempt_seen={attempt} signature={signature}",
                    "--- headers",
                    *(f"{name}: {value}" for name, value in self.headers.items()),
                    "--- body",
                    format_body(body),
                    f"--- responding {status} after {delay} s",
                ]
                print("\n".join(lines), flush=True)
            if delay > 0:
                time.sleep(delay)
            response = json.dumps({"received": True, "signature": signature}).encode()
            try:
                self.send_response(status)
                if location and 300 <= status < 400:
                    self.send_header("Location", location)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(response)
            except (BrokenPipeError, ConnectionResetError):
                # The sender gave up after its timeout; expected in the slow-receiver scenario.
                print(f"#{number} sender closed the connection before the response", flush=True)

        def log_message(self, format: str, *args) -> None:
            return

    return WebhookHandler


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Local receiver for Data Quality Monitor webhooks."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--status", type=int, default=200, help="HTTP status code to return")
    parser.add_argument("--delay", type=float, default=0.0, help="seconds to wait before answering")
    parser.add_argument("--location", help="Location header sent with 3xx responses")
    parser.add_argument("--secret", help="signing secret; prompted with getpass when omitted")
    args = parser.parse_args(argv)
    if not 100 <= args.status <= 599:
        parser.error("--status must be between 100 and 599")
    if args.delay < 0:
        parser.error("--delay must not be negative")
    return args


def main(argv: list[str] | None = None) -> None:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    secret = args.secret if args.secret is not None else getpass.getpass("Webhook secret: ")
    handler = make_handler(secret, args.status, args.delay, args.location)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(
        f"Listening on http://{args.host}:{args.port}/ (status {args.status}, "
        f"delay {args.delay} s). Ctrl+C stops.",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
