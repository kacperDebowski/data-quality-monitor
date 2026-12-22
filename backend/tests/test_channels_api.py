import json

import pytest
from sqlalchemy import event

import celery_worker
import models
import routers.notifications
from crypto import decrypt_text, encrypt_text
from webhooks import sign

SECRET = "sekret-testowy-123456"
PUBLIC_URL = "https://hooks.example.com/services/T0/B1/tajny-token?x=1"
LEAKS = ("tajny-token", "/services/", SECRET)


@pytest.fixture
def public_dns(fake_dns):
    fake_dns["hooks.example.com"] = ["93.184.216.34"]
    return fake_dns


@pytest.fixture
def connection_id(client):
    payload = {"name": "Sklep", "connection_uri": "postgresql://u:p@127.0.0.1:5433/db"}
    return client.post("/connections/", json=payload).json()["id"]


def channel_payload(**overrides):
    payload = {
        "url": PUBLIC_URL,
        "secret": SECRET,
        "kinds": ["rule_failed", "dqs_below_threshold"],
    }
    payload.update(overrides)
    return payload


def create_channel(client, connection_id, **overrides):
    return client.post(f"/connections/{connection_id}/channels", json=channel_payload(**overrides))


def assert_no_leak(response):
    for secret_part in LEAKS:
        assert secret_part not in response.text


def stored_channel(session_factory, channel_id):
    with session_factory() as db:
        channel = db.get(models.NotificationChannel, channel_id)
        return decrypt_text(channel.url_encrypted), decrypt_text(channel.secret_encrypted)


# --- Channels ---


def test_create_channel_returns_masked_address_only(
    client, connection_id, public_dns, session_factory
):
    response = create_channel(client, connection_id)

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "id": body["id"],
        "database_id": connection_id,
        "channel_type": "webhook",
        "url_label": "https://hooks.example.com",
        "kinds": ["rule_failed", "dqs_below_threshold"],
        "is_active": True,
        "created_at": body["created_at"],
    }
    assert_no_leak(response)
    assert stored_channel(session_factory, body["id"]) == (PUBLIC_URL, SECRET)


def test_channels_are_listed_per_database(client, connection_id, public_dns):
    create_channel(client, connection_id)
    other_id = client.post(
        "/connections/", json={"name": "Inna", "connection_uri": "postgresql://u:p@h/db"}
    ).json()["id"]
    create_channel(client, other_id)

    response = client.get(f"/connections/{connection_id}/channels")

    assert response.status_code == 200
    assert [item["database_id"] for item in response.json()] == [connection_id]
    assert_no_leak(response)


def test_channel_of_unknown_database_returns_404(client, public_dns):
    assert create_channel(client, 999).status_code == 404
    assert client.get("/connections/999/channels").status_code == 404


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"url": "ftp://hooks.example.com/a"}, "http:// lub https://"),
        ({"url": "https://u:p@hooks.example.com/a"}, "danych logowania"),
        ({"secret": "krotki"}, "secret"),
        ({"kinds": []}, "kinds"),
        ({"kinds": ["rule_failed", "rule_failed"]}, "nie mogą się powtarzać"),
        ({"kinds": ["unknown"]}, "kinds"),
        ({"channel_type": "email"}, "channel_type"),
    ],
)
def test_invalid_channels_are_rejected(client, connection_id, public_dns, overrides, message):
    response = create_channel(client, connection_id, **overrides)

    assert response.status_code == 422
    assert message in response.text


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080/hook",
        "http://localhost.test/hook",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/hook",
        "http://[::1]/hook",
    ],
)
def test_local_and_private_targets_are_rejected(client, connection_id, fake_dns, url):
    fake_dns["localhost.test"] = ["127.0.0.1"]

    response = create_channel(client, connection_id, url=url)

    assert response.status_code == 422
    assert "ochrona przed SSRF" in response.json()["detail"]


def test_switch_allows_local_targets(client, connection_id, allow_private_webhooks):
    response = create_channel(client, connection_id, url="http://127.0.0.1:8080/hook")

    assert response.status_code == 200
    assert response.json()["url_label"] == "http://127.0.0.1:8080"


def test_unresolvable_host_is_rejected(client, connection_id, fake_dns):
    response = create_channel(client, connection_id, url="https://missing.example.com/a")

    assert response.status_code == 422
    assert "rozwiązać nazwy hosta" in response.json()["detail"]


def test_update_without_secret_keeps_it(client, connection_id, public_dns, session_factory):
    channel_id = create_channel(client, connection_id).json()["id"]

    for secret_value in (None, ""):
        payload = {"kinds": ["statistical_outlier"], "is_active": False}
        if secret_value is not None:
            payload["secret"] = secret_value
        response = client.patch(f"/channels/{channel_id}", json=payload)

        assert response.status_code == 200
        assert (response.json()["kinds"], response.json()["is_active"]) == (
            ["statistical_outlier"],
            False,
        )
    assert stored_channel(session_factory, channel_id) == (PUBLIC_URL, SECRET)


def test_update_replaces_address_and_secret(client, connection_id, public_dns, session_factory):
    channel_id = create_channel(client, connection_id).json()["id"]
    public_dns["other.example.com"] = ["93.184.216.35"]

    response = client.patch(
        f"/channels/{channel_id}",
        json={"url": "https://other.example.com/new-token", "secret": "nowy-sekret-1234567"},
    )

    assert response.status_code == 200
    assert response.json()["url_label"] == "https://other.example.com"
    assert "new-token" not in response.text and "nowy-sekret" not in response.text
    assert stored_channel(session_factory, channel_id) == (
        "https://other.example.com/new-token",
        "nowy-sekret-1234567",
    )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"url": "http://10.0.0.5/hook"}, "ochrona przed SSRF"),
        ({"channel_type": "webhook"}, "Nie można zmienić pola channel_type"),
        ({"database_id": 2}, "Nie można zmienić pola database_id"),
        ({"secret": "krotki"}, "co najmniej 16 znaków"),
        ({"kinds": None}, "nie może być puste"),
    ],
)
def test_invalid_updates_are_rejected(client, connection_id, public_dns, changes, message):
    channel_id = create_channel(client, connection_id).json()["id"]

    response = client.patch(f"/channels/{channel_id}", json=changes)

    assert response.status_code == 422
    assert message in response.text


def test_delete_channel_removes_its_deliveries(client, connection_id, public_dns, session_factory):
    channel_id = create_channel(client, connection_id).json()["id"]
    add_delivery(session_factory, connection_id, channel_id, models.DeliveryStatus.FAILED)

    response = client.delete(f"/channels/{channel_id}")

    assert response.json() == {"status": "success", "message": f"Kanał {channel_id} usunięty"}
    assert client.patch(f"/channels/{channel_id}", json={}).status_code == 404
    with session_factory() as db:
        assert db.query(models.NotificationDelivery).count() == 0
        assert db.query(models.Notification).count() == 1


def test_deleting_the_database_removes_its_channels(
    client, connection_id, public_dns, session_factory
):
    channel_id = create_channel(client, connection_id).json()["id"]
    add_delivery(session_factory, connection_id, channel_id, models.DeliveryStatus.SENT)

    client.delete(f"/connections/{connection_id}")

    with session_factory() as db:
        assert db.query(models.NotificationChannel).count() == 0
        assert db.query(models.NotificationDelivery).count() == 0


# --- Test message ---


def test_test_message_is_signed_and_creates_nothing(
    client, connection_id, webhook_receiver, allow_private_webhooks, session_factory
):
    channel_id = create_channel(client, connection_id, url=webhook_receiver.url()).json()["id"]

    response = client.post(f"/channels/{channel_id}/test")

    assert response.status_code == 200
    body = response.json()
    assert (body["channel_id"], body["ok"], body["status_code"]) == (channel_id, True, 200)
    assert body["message"] == "Odbiorca przyjął wiadomość (HTTP 200)."
    request = webhook_receiver.requests[0]
    assert request["headers"]["X-DQM-Signature"] == sign(request["body"], SECRET)
    payload = json.loads(request["body"])
    assert (payload["test"], payload["kind"], payload["event_id"]) == (True, "test", None)
    assert "testowa" in payload["message"]
    with session_factory() as db:
        assert db.query(models.Notification).count() == 0
        assert db.query(models.NotificationDelivery).count() == 0


def test_failed_test_message_is_a_result_not_an_error(
    client, connection_id, webhook_receiver, allow_private_webhooks
):
    channel_id = create_channel(client, connection_id, url=webhook_receiver.url()).json()["id"]
    webhook_receiver.status = 500

    body = client.post(f"/channels/{channel_id}/test").json()

    assert (body["ok"], body["status_code"]) == (False, 500)
    assert body["message"] == "Odbiorca zwrócił kod HTTP 500."


def test_test_message_to_private_target_is_blocked(
    client, connection_id, webhook_receiver, session_factory
):
    # Allowed when stored (e.g. with the switch on), blocked again before sending.
    with session_factory() as db:
        channel = models.NotificationChannel(
            database_id=connection_id,
            channel_type=models.NotificationChannelType.WEBHOOK,
            url_encrypted=encrypt_text(webhook_receiver.url()),
            secret_encrypted=encrypt_text(SECRET),
            kinds=["rule_failed"],
        )
        db.add(channel)
        db.commit()
        channel_id = channel.id

    body = client.post(f"/channels/{channel_id}/test").json()

    assert body["ok"] is False
    assert "ochrona przed SSRF" in body["message"]
    assert webhook_receiver.requests == []


# --- Roles ---


@pytest.mark.parametrize("role", ["steward", "viewer"])
def test_channels_are_admin_only(client, client_as, connection_id, public_dns, role):
    channel_id = create_channel(client, connection_id).json()["id"]
    other = client_as(role)

    responses = [
        other.get(f"/connections/{connection_id}/channels"),
        other.post(f"/connections/{connection_id}/channels", json=channel_payload()),
        other.patch(f"/channels/{channel_id}", json={"is_active": False}),
        other.delete(f"/channels/{channel_id}"),
        other.post(f"/channels/{channel_id}/test"),
    ]

    assert [response.status_code for response in responses] == [403] * 5


def test_channels_require_login(client_as, connection_id):
    assert client_as().get(f"/connections/{connection_id}/channels").status_code == 401


# --- Deliveries in notifications and retry ---


def add_delivery(session_factory, connection_id, channel_id, status, **fields):
    with session_factory() as db:
        notification = models.Notification(
            database_id=connection_id,
            kind=models.NotificationKind.DQS_BELOW_THRESHOLD,
            message="Data Quality Score bazy „Sklep” spadł do 50,00%, poniżej progu 90,00%.",
        )
        delivery = models.NotificationDelivery(
            notification=notification, channel_id=channel_id, status=status, **fields
        )
        db.add(delivery)
        db.commit()
        return notification.id, delivery.id


@pytest.fixture
def queued(monkeypatch):
    """Delivery ids published by the retry endpoint; the publish options are checked as well."""
    ids = []

    def apply_async(args, **options):
        assert options == celery_worker.FAST_PUBLISH_OPTIONS
        ids.append(args[0])

    monkeypatch.setattr(celery_worker.deliver_notification, "apply_async", apply_async)
    return ids


def test_notification_deliveries_are_returned_to_every_role(
    client, client_as, connection_id, public_dns, session_factory
):
    channel_id = create_channel(client, connection_id).json()["id"]
    notification_id, delivery_id = add_delivery(
        session_factory,
        connection_id,
        channel_id,
        models.DeliveryStatus.FAILED,
        attempts=3,
        error_message="Odbiorca zwrócił kod HTTP 500.",
    )

    response = client_as("viewer").get("/notifications/")

    assert response.status_code == 200
    [item] = response.json()
    assert item["id"] == notification_id
    [delivery] = item["deliveries"]
    assert delivery == {
        "id": delivery_id,
        "channel_id": channel_id,
        "channel_label": "https://hooks.example.com",
        "status": "failed",
        "attempts": 3,
        "last_attempt_at": None,
        "error_message": "Odbiorca zwrócił kod HTTP 500.",
    }
    assert_no_leak(response)


def test_notification_without_channels_has_empty_deliveries(client, connection_id, session_factory):
    with session_factory() as db:
        db.add(
            models.Notification(
                database_id=connection_id,
                kind=models.NotificationKind.RULE_FAILED,
                message="Reguła nie przeszła.",
            )
        )
        db.commit()

    assert client.get("/notifications/").json()[0]["deliveries"] == []


def test_acknowledged_notification_keeps_its_deliveries(
    client, connection_id, public_dns, session_factory
):
    channel_id = create_channel(client, connection_id).json()["id"]
    notification_id, _ = add_delivery(
        session_factory, connection_id, channel_id, models.DeliveryStatus.SENT, attempts=1
    )

    response = client.post(f"/notifications/{notification_id}/ack")

    assert response.status_code == 200
    assert response.json()["deliveries"][0]["status"] == "sent"


def count_queries(client, engine, path):
    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get(path)
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert response.status_code == 200
    return len(statements)


def test_deliveries_take_one_extra_query(
    client, connection_id, public_dns, session_factory, migrated_engine
):
    channel_id = create_channel(client, connection_id).json()["id"]
    add_delivery(session_factory, connection_id, channel_id, models.DeliveryStatus.SENT)
    one = count_queries(client, migrated_engine, "/notifications/")

    for _ in range(5):
        add_delivery(session_factory, connection_id, channel_id, models.DeliveryStatus.FAILED)
    many = count_queries(client, migrated_engine, "/notifications/")

    assert one == many


@pytest.mark.parametrize("role", ["steward", "admin"])
def test_failed_delivery_can_be_retried(
    client, client_as, connection_id, public_dns, session_factory, queued, role
):
    channel_id = create_channel(client, connection_id).json()["id"]
    _, delivery_id = add_delivery(
        session_factory,
        connection_id,
        channel_id,
        models.DeliveryStatus.FAILED,
        attempts=3,
        error_message="Odbiorca zwrócił kod HTTP 500.",
    )

    retrying = client if role == "admin" else client_as(role)

    response = retrying.post(f"/deliveries/{delivery_id}/retry")

    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["attempts"], body["error_message"]) == ("pending", 0, None)
    assert body["channel_label"] == "https://hooks.example.com"
    assert queued == [delivery_id]


def test_retry_reports_unavailable_queue_and_can_be_repeated(
    client, connection_id, public_dns, session_factory, monkeypatch
):
    channel_id = create_channel(client, connection_id).json()["id"]
    _, delivery_id = add_delivery(
        session_factory, connection_id, channel_id, models.DeliveryStatus.FAILED, attempts=3
    )

    def broker_down(args, **options):
        raise ConnectionError("broker unavailable")

    monkeypatch.setattr(celery_worker.deliver_notification, "apply_async", broker_down)
    response = client.post(f"/deliveries/{delivery_id}/retry")

    assert response.status_code == 503
    assert response.json()["detail"] == routers.notifications.QUEUE_UNAVAILABLE_MESSAGE
    with session_factory() as db:
        delivery = db.get(models.NotificationDelivery, delivery_id)
        assert delivery.status == models.DeliveryStatus.FAILED
        assert delivery.error_message == celery_worker.QUEUE_FAILED_MESSAGE

    queued = []

    def apply_async(args, **options):
        queued.append(args[0])

    monkeypatch.setattr(celery_worker.deliver_notification, "apply_async", apply_async)
    response = client.post(f"/deliveries/{delivery_id}/retry")

    assert response.status_code == 200
    assert response.json()["status"] == "pending"
    assert queued == [delivery_id]


@pytest.mark.parametrize("status", [models.DeliveryStatus.PENDING, models.DeliveryStatus.SENT])
def test_only_failed_deliveries_can_be_retried(
    client, connection_id, public_dns, session_factory, queued, status
):
    channel_id = create_channel(client, connection_id).json()["id"]
    _, delivery_id = add_delivery(session_factory, connection_id, channel_id, status)

    response = client.post(f"/deliveries/{delivery_id}/retry")

    assert response.status_code == 409
    assert response.json()["detail"] == "Ponowić można tylko dostawę, która się nie powiodła."
    assert queued == []


def test_retry_of_unknown_delivery_returns_404(client, queued):
    assert client.post("/deliveries/999/retry").status_code == 404


def test_viewer_cannot_retry(client, client_as, connection_id, public_dns, session_factory, queued):
    channel_id = create_channel(client, connection_id).json()["id"]
    _, delivery_id = add_delivery(
        session_factory, connection_id, channel_id, models.DeliveryStatus.FAILED
    )

    assert client_as("viewer").post(f"/deliveries/{delivery_id}/retry").status_code == 403
    assert queued == []
