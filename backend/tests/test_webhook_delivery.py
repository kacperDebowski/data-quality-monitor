import json

import pytest

import alerts
import celery_worker
import models
from crypto import encrypt_text
from webhooks import sign

SECRET = "sekret-testowy-123456"
Kind = models.NotificationKind
Status = models.DeliveryStatus


@pytest.fixture(autouse=True)
def worker_session(monkeypatch, session_factory):
    monkeypatch.setattr(celery_worker, "SessionLocal", session_factory)


@pytest.fixture
def queued(monkeypatch):
    """Delivery ids passed to deliver_notification.delay instead of the broker."""
    ids = []
    monkeypatch.setattr(celery_worker.deliver_notification, "delay", ids.append)
    return ids


@pytest.fixture
def db(session_factory):
    session = session_factory()
    yield session
    session.close()


def add_connection(db, name="Sklep", threshold=0.9):
    connection = models.DatabaseConnection(
        name=name, connection_uri_encrypted="x", dqs_alert_threshold=threshold
    )
    db.add(connection)
    db.commit()
    return connection


def add_channel(db, connection, url, kinds=(Kind.DQS_BELOW_THRESHOLD,), is_active=True):
    channel = models.NotificationChannel(
        database=connection,
        channel_type=models.NotificationChannelType.WEBHOOK,
        url_encrypted=encrypt_text(url),
        secret_encrypted=encrypt_text(SECRET),
        kinds=[kind.value for kind in kinds],
        is_active=is_active,
    )
    db.add(channel)
    db.commit()
    return channel


def dqs_alert(db, connection):
    """Raises DQS_BELOW_THRESHOLD through the production path (alerts.notify_dqs)."""
    snapshot = models.DqsSnapshot(database_id=connection.id, dqs=0.5, dimension_scores={})
    db.add(snapshot)
    db.commit()
    return alerts.notify_dqs(db, connection, snapshot, previous_dqs=None)


def deliveries(db):
    db.expire_all()
    return db.query(models.NotificationDelivery).order_by(models.NotificationDelivery.id).all()


# --- Creating deliveries ---


def test_delivery_is_created_for_matching_active_channels_only(db):
    connection = add_connection(db)
    other = add_connection(db, "Hurtownia")
    matching = add_channel(db, connection, "https://a.example.com/hook")
    add_channel(db, connection, "https://b.example.com/hook", kinds=(Kind.RULE_FAILED,))
    add_channel(db, connection, "https://c.example.com/hook", is_active=False)
    add_channel(db, other, "https://d.example.com/hook")

    notification = dqs_alert(db, connection)

    created = deliveries(db)
    assert [(item.channel_id, item.notification_id) for item in created] == [
        (matching.id, notification.id)
    ]
    assert (created[0].status, created[0].attempts) == (Status.PENDING, 0)


def test_failure_of_the_delivery_layer_keeps_the_notification(db, monkeypatch):
    connection = add_connection(db)
    add_channel(db, connection, "https://a.example.com/hook")
    monkeypatch.setattr(alerts, "NotificationChannel", None)

    notification = dqs_alert(db, connection)

    assert notification.id is not None
    assert db.query(models.Notification).count() == 1
    assert deliveries(db) == []


def test_worker_queues_deliveries_after_commit(
    session_factory, source_database_url, queued, monkeypatch
):
    from crypto import encrypt_connection_uri

    with session_factory() as session:
        connection = add_connection(session, threshold=0.95)
        connection.connection_uri_encrypted = encrypt_connection_uri(source_database_url)
        add_channel(
            session,
            connection,
            "https://a.example.com/hook",
            kinds=(Kind.RULE_FAILED, Kind.DQS_BELOW_THRESHOLD),
        )
        rule = models.ValidationRule(
            database=connection,
            name="Brakujące e-maile",
            rule_type=models.RuleType.BUILT_IN,
            check_type=models.CheckType.NULL_CHECK,
            dimension=models.QualityDimension.COMPLETENESS,
            target_table="dq_source.customers",
            target_column="email",
        )
        session.add(rule)
        session.commit()
        rule_id = rule.id

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["notifications"] == ["rule_failed", "dqs_below_threshold"]
    with session_factory() as session:
        stored = session.query(models.NotificationDelivery).order_by("id").all()
        assert queued == [item.id for item in stored]
        assert len(stored) == 2


def test_queue_failure_marks_the_delivery_failed(db, monkeypatch):
    connection = add_connection(db)
    add_channel(db, connection, "https://a.example.com/hook")
    notification = dqs_alert(db, connection)

    def broker_down(delivery_id):
        raise ConnectionError("broker unavailable")

    monkeypatch.setattr(celery_worker.deliver_notification, "delay", broker_down)

    celery_worker.queue_deliveries(db, [notification])

    delivery = deliveries(db)[0]
    assert delivery.status == Status.FAILED
    assert delivery.error_message == celery_worker.QUEUE_FAILED_MESSAGE


# --- Sending ---


class RetryRequested(Exception):
    def __init__(self, countdown):
        self.countdown = countdown


@pytest.fixture
def retries(monkeypatch):
    """Countdowns of self.retry; the task must not sleep (--pool=solo, ADR-004)."""
    countdowns = []

    def retry(countdown=None, **kwargs):
        countdowns.append(countdown)
        return RetryRequested(countdown)

    monkeypatch.setattr(celery_worker.deliver_notification, "retry", retry)
    return countdowns


def run_delivery(delivery_id, retries_done=0):
    task = celery_worker.deliver_notification
    task.push_request(retries=retries_done)
    try:
        return task.run(delivery_id)
    finally:
        task.pop_request()


@pytest.fixture
def pending_delivery(db, webhook_receiver, allow_private_webhooks):
    connection = add_connection(db)
    add_channel(db, connection, webhook_receiver.url())
    dqs_alert(db, connection)
    return deliveries(db)[0].id


def test_successful_delivery_sends_signed_metadata(db, webhook_receiver, pending_delivery):
    result = run_delivery(pending_delivery)

    assert result["status"] == "sent"
    delivery = deliveries(db)[0]
    assert (delivery.status, delivery.attempts, delivery.error_message) == (Status.SENT, 1, None)
    assert delivery.delivered_at == delivery.last_attempt_at is not None
    request = webhook_receiver.requests[0]
    assert request["headers"]["X-DQM-Signature"] == sign(request["body"], SECRET)
    assert request["headers"]["X-DQM-Event"] == "dqs_below_threshold"
    assert request["headers"]["X-DQM-Delivery"] == str(delivery.id)
    payload = json.loads(request["body"])
    assert set(payload) == {
        "event_id",
        "kind",
        "test",
        "created_at",
        "sent_at",
        "database",
        "rule",
        "message",
        "url",
    }
    assert payload["event_id"] == delivery.notification_id
    assert (payload["kind"], payload["test"], payload["rule"]) == (
        "dqs_below_threshold",
        False,
        None,
    )
    assert payload["database"]["name"] == "Sklep"
    assert payload["message"].startswith("Data Quality Score bazy „Sklep” spadł do 50,00%")
    assert payload["url"] == "http://localhost:5173/notifications"
    assert payload["created_at"].endswith("Z")


def test_server_error_is_retried_with_growing_delay(
    db, webhook_receiver, pending_delivery, retries
):
    webhook_receiver.status = 500

    with pytest.raises(RetryRequested):
        run_delivery(pending_delivery)
    with pytest.raises(RetryRequested):
        run_delivery(pending_delivery, retries_done=1)

    assert retries == list(celery_worker.DELIVERY_RETRY_DELAYS_SECONDS)
    delivery = deliveries(db)[0]
    assert (delivery.status, delivery.attempts) == (Status.PENDING, 2)
    assert delivery.error_message == "Odbiorca zwrócił kod HTTP 500."


def test_delivery_fails_after_the_third_attempt(db, webhook_receiver, pending_delivery, retries):
    webhook_receiver.status = 503
    for done in range(2):
        with pytest.raises(RetryRequested):
            run_delivery(pending_delivery, retries_done=done)

    result = run_delivery(pending_delivery, retries_done=2)

    assert result["status"] == "failed"
    delivery = deliveries(db)[0]
    assert (delivery.status, delivery.attempts) == (Status.FAILED, 3)
    assert delivery.error_message == "Odbiorca zwrócił kod HTTP 503."
    assert len(webhook_receiver.requests) == 3
    assert len(retries) == 2


def test_timeout_is_retried(db, webhook_receiver, pending_delivery, retries, monkeypatch):
    import webhooks

    monkeypatch.setattr(webhooks, "TIMEOUT_SECONDS", 0.3)
    webhook_receiver.delay_seconds = 1

    with pytest.raises(RetryRequested):
        run_delivery(pending_delivery)

    assert "limicie czasu" in deliveries(db)[0].error_message


@pytest.mark.parametrize("status", [302, 400, 404])
def test_redirects_and_client_errors_fail_at_once(
    db, webhook_receiver, pending_delivery, retries, status
):
    webhook_receiver.status = status

    result = run_delivery(pending_delivery)

    assert result["status"] == "failed"
    assert retries == []
    assert f"HTTP {status}" in deliveries(db)[0].error_message


def test_private_target_fails_without_sending(db, webhook_receiver, retries, monkeypatch):
    connection = add_connection(db)
    add_channel(db, connection, webhook_receiver.url())
    dqs_alert(db, connection)

    run_delivery(deliveries(db)[0].id)

    delivery = deliveries(db)[0]
    assert delivery.status == Status.FAILED
    assert "ochrona przed SSRF" in delivery.error_message
    assert webhook_receiver.requests == []
    assert retries == []


def test_inactive_channel_fails_the_delivery(db, webhook_receiver, pending_delivery):
    channel = deliveries(db)[0].channel
    channel.is_active = False
    db.commit()

    run_delivery(pending_delivery)

    assert deliveries(db)[0].error_message == "Kanał jest nieaktywny."
    assert webhook_receiver.requests == []


def test_only_pending_deliveries_are_sent(db, webhook_receiver, pending_delivery):
    run_delivery(pending_delivery)

    assert run_delivery(pending_delivery)["status"] == "skipped"
    assert len(webhook_receiver.requests) == 1
