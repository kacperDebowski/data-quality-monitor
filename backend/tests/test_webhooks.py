import hashlib
import hmac
import json

import pytest

import webhooks
from webhooks import (
    PRIVATE_TARGET_MESSAGE,
    WebhookResolveError,
    WebhookUrlError,
    mask_webhook_url,
    send_webhook,
    sign,
    validate_webhook_url,
)

SECRET = "sekret-testowy-123456"


def test_signature_matches_known_hmac_sha256_vector():
    # Reference value of HMAC-SHA256(key="key", "The quick brown fox jumps over the lazy dog").
    assert sign(b"The quick brown fox jumps over the lazy dog", "key") == (
        "sha256=f7bc83f430538424b13298e6aa6fb143ef4d59a14946175997479dbc2d1a3cd8"
    )


@pytest.mark.parametrize(
    ("url", "label"),
    [
        ("https://hooks.example.com/services/T0/B1/token?x=1", "https://hooks.example.com"),
        ("http://Hooks.Example.com:8080/a", "http://hooks.example.com:8080"),
        ("https://[2001:db8::1]:8443/a", "https://[2001:db8::1]:8443"),
    ],
)
def test_masked_address_keeps_only_scheme_and_host(url, label):
    assert mask_webhook_url(url) == label


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("ftp://hooks.example.com/a", "http:// lub https://"),
        ("file:///etc/passwd", "http:// lub https://"),
        ("https:///path", "nazwę hosta"),
        ("https://user:pass@hooks.example.com/a", "danych logowania"),
        ("https://hooks.example.com:99999/a", "numer portu"),
    ],
)
def test_malformed_addresses_are_rejected(fake_dns, url, message):
    with pytest.raises(WebhookUrlError, match=message):
        validate_webhook_url(url, allow_private=False)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "::1",
        "10.0.0.5",
        "172.16.3.4",
        "192.168.1.10",
        "169.254.169.254",
        "fe80::1",
        "fc00::1",
        "0.0.0.0",
        "100.64.0.1",
        "240.0.0.1",
        "224.0.0.1",
        "::ffff:127.0.0.1",
        "64:ff9b::a00:5",
        "64:ff9b::7f00:1",
    ],
    ids=[
        "loopback",
        "loopback-v6",
        "private-10",
        "private-172",
        "private-192",
        "link-local-metadata",
        "link-local-v6",
        "unique-local-v6",
        "unspecified",
        "shared-cgnat",
        "reserved",
        "multicast",
        "v4-mapped-loopback",
        "nat64-private",
        "nat64-loopback",
    ],
)
def test_local_private_and_reserved_targets_are_rejected(fake_dns, address):
    fake_dns["hooks.example.com"] = [address]

    with pytest.raises(WebhookUrlError, match="ochrona przed SSRF"):
        validate_webhook_url("https://hooks.example.com/a", allow_private=False)


def test_every_resolved_address_is_checked(fake_dns):
    fake_dns["hooks.example.com"] = ["93.184.216.34", "10.0.0.5"]

    with pytest.raises(WebhookUrlError):
        validate_webhook_url("https://hooks.example.com/a", allow_private=False)


def test_public_target_is_accepted(fake_dns):
    fake_dns["hooks.example.com"] = ["93.184.216.34", "2606:2800:220:1::1"]

    validate_webhook_url("https://hooks.example.com/a", allow_private=False)


def test_switch_allows_local_targets(fake_dns):
    validate_webhook_url("http://127.0.0.1:9000/a", allow_private=True)


def test_unknown_host_is_a_resolve_error(fake_dns):
    with pytest.raises(WebhookResolveError, match="rozwiązać nazwy hosta"):
        validate_webhook_url("https://missing.example.com/a", allow_private=False)


def post(receiver, allow_private=True, url=None, body=b'{"a":1}'):
    return send_webhook(url or receiver.url(), SECRET, body, {}, allow_private)


def test_success_sends_signed_json(webhook_receiver):
    body = json.dumps({"kind": "rule_failed"}).encode()

    result = post(webhook_receiver, body=body)

    assert (result.ok, result.status_code) == (True, 200)
    request = webhook_receiver.requests[0]
    expected = hmac.new(SECRET.encode(), request["body"], hashlib.sha256).hexdigest()
    assert request["headers"]["X-DQM-Signature"] == f"sha256={expected}"
    assert request["headers"]["Content-Type"] == "application/json; charset=utf-8"
    assert request["body"] == body
    assert request["path"] == "/hook"


@pytest.mark.parametrize("status", [500, 503, 408, 429])
def test_server_errors_are_retryable(webhook_receiver, status):
    webhook_receiver.status = status

    result = post(webhook_receiver)

    assert (result.ok, result.retryable, result.status_code) == (False, True, status)
    assert result.message == f"Odbiorca zwrócił kod HTTP {status}."


def test_client_errors_are_permanent(webhook_receiver):
    webhook_receiver.status = 404

    result = post(webhook_receiver)

    assert (result.ok, result.retryable) == (False, False)
    assert "HTTP 404" in result.message


def test_redirect_is_not_followed(webhook_receiver):
    webhook_receiver.status = 302
    webhook_receiver.headers = {"Location": "http://169.254.169.254/latest/meta-data/"}

    result = post(webhook_receiver)

    assert (result.ok, result.retryable) == (False, False)
    assert "przekierowanie" in result.message
    assert len(webhook_receiver.requests) == 1


def test_timeout_is_retryable(webhook_receiver, monkeypatch):
    monkeypatch.setattr(webhooks, "TIMEOUT_SECONDS", 0.3)
    webhook_receiver.delay_seconds = 1

    result = post(webhook_receiver)

    assert (result.ok, result.retryable) == (False, True)
    assert "limicie czasu" in result.message


def test_refused_connection_is_retryable(webhook_receiver):
    url = webhook_receiver.url()
    webhook_receiver.close()

    result = send_webhook(url, SECRET, b"{}", {}, True)

    assert (result.ok, result.retryable) == (False, True)
    assert result.message == "Nie można połączyć się z odbiorcą."


def test_private_target_is_blocked_before_sending(webhook_receiver):
    result = post(webhook_receiver, allow_private=False)

    assert (result.ok, result.retryable, result.message) == (False, False, PRIVATE_TARGET_MESSAGE)
    assert webhook_receiver.requests == []


def test_connection_uses_the_checked_address_with_the_original_host(webhook_receiver, fake_dns):
    # The name resolves once; the request goes to that address and keeps the name in Host.
    fake_dns["hooks.internal.test"] = ["127.0.0.1"]
    url = f"http://hooks.internal.test:{webhook_receiver.port}/hook"

    result = post(webhook_receiver, url=url)

    assert result.ok
    assert webhook_receiver.requests[0]["headers"]["Host"] == (
        f"hooks.internal.test:{webhook_receiver.port}"
    )


def test_next_checked_address_is_tried_when_the_first_refuses(webhook_receiver, fake_dns):
    # Nothing listens on ::1 at the receiver's port; the receiver itself listens on 127.0.0.1.
    fake_dns["hooks.internal.test"] = ["::1", "127.0.0.1"]

    result = post(webhook_receiver, url=f"http://hooks.internal.test:{webhook_receiver.port}/a")

    assert result.ok
    assert len(webhook_receiver.requests) == 1


def test_all_unreachable_addresses_give_a_retryable_result(webhook_receiver, fake_dns):
    fake_dns["hooks.internal.test"] = ["::1", "127.0.0.1"]
    url = f"http://hooks.internal.test:{webhook_receiver.port}/a"
    webhook_receiver.close()

    result = send_webhook(url, SECRET, b"{}", {}, True)

    assert (result.ok, result.retryable) == (False, True)
    assert result.message == "Nie można połączyć się z odbiorcą."
