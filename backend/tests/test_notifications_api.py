from datetime import datetime, timedelta

import pytest

import models

URI = "postgresql+pg8000://reader:s3cret@127.0.0.1:5433/source_db"
START = datetime(2026, 1, 1)


def create_connection(client, **fields):
    payload = {"name": "Sklep", "connection_uri": URI, **fields}
    return client.post("/connections/", json=payload)


# --- Connection alert threshold ---


def test_threshold_is_stored_on_create_and_returned(client):
    body = create_connection(client, dqs_alert_threshold=0.9).json()

    assert body["dqs_alert_threshold"] == 0.9
    assert client.get(f"/connections/{body['id']}").json()["dqs_alert_threshold"] == 0.9


def test_threshold_defaults_to_disabled(client):
    assert create_connection(client).json()["dqs_alert_threshold"] is None


def test_update_connection_name_and_threshold(client):
    connection_id = create_connection(client).json()["id"]

    response = client.patch(
        f"/connections/{connection_id}", json={"name": "Hurtownia", "dqs_alert_threshold": 0.8}
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["name"], body["dqs_alert_threshold"]) == ("Hurtownia", 0.8)
    assert "s3cret" not in response.text


def test_null_threshold_disables_alert_and_keeps_name(client):
    connection_id = create_connection(client, dqs_alert_threshold=0.9).json()["id"]

    body = client.patch(f"/connections/{connection_id}", json={"dqs_alert_threshold": None}).json()

    assert (body["name"], body["dqs_alert_threshold"]) == ("Sklep", None)


@pytest.mark.parametrize(
    "changes",
    [{"dqs_alert_threshold": 1.5}, {"dqs_alert_threshold": -0.1}, {"name": ""}, {"name": None}],
)
def test_invalid_connection_updates_are_rejected(client, changes):
    connection_id = create_connection(client).json()["id"]

    assert client.patch(f"/connections/{connection_id}", json=changes).status_code == 422


def test_connection_uri_cannot_be_changed(client):
    connection_id = create_connection(client).json()["id"]

    response = client.patch(f"/connections/{connection_id}", json={"connection_uri": URI})

    assert response.status_code == 422
    assert "Nie można zmienić pola connection_uri" in response.text


def test_invalid_threshold_on_create_is_rejected(client):
    assert create_connection(client, dqs_alert_threshold=2).status_code == 422


def test_update_of_unknown_connection_returns_404(client):
    assert client.patch("/connections/999", json={"name": "x"}).status_code == 404


# --- Notifications ---


@pytest.fixture
def stored(client, session_factory):
    first = create_connection(client).json()["id"]
    second = create_connection(client, name="Hurtownia").json()["id"]
    kinds = models.NotificationKind
    rows = [
        (first, kinds.RULE_FAILED, 0, None),
        (first, kinds.DQS_BELOW_THRESHOLD, 1, START),
        (second, kinds.STATISTICAL_OUTLIER, 2, None),
    ]
    with session_factory() as db:
        for database_id, kind, minutes, acknowledged_at in rows:
            db.add(
                models.Notification(
                    database_id=database_id,
                    kind=kind,
                    message=kind.value,
                    created_at=START + timedelta(minutes=minutes),
                    acknowledged_at=acknowledged_at,
                )
            )
        db.commit()
    return first, second


def messages(client, **params):
    response = client.get("/notifications/", params=params)
    assert response.status_code == 200
    return [item["message"] for item in response.json()]


def test_notifications_are_listed_newest_first(client, stored):
    assert messages(client) == ["statistical_outlier", "dqs_below_threshold", "rule_failed"]


def test_notifications_filtered_by_database_and_state(client, stored):
    first, second = stored

    assert messages(client, database_id=second) == ["statistical_outlier"]
    assert messages(client, unread=True) == ["statistical_outlier", "rule_failed"]
    assert messages(client, unread=False) == ["dqs_below_threshold"]
    assert messages(client, database_id=first, unread=True) == ["rule_failed"]


def test_notifications_are_paginated(client, stored):
    assert messages(client, limit=1, offset=1) == ["dqs_below_threshold"]


def test_notification_fields(client, stored):
    entry = client.get("/notifications/", params={"database_id": stored[1]}).json()[0]

    assert entry["kind"] == "statistical_outlier"
    assert (entry["rule_id"], entry["acknowledged_at"]) == (None, None)


def test_acknowledge_sets_time_once(client, stored):
    notification_id = client.get("/notifications/", params={"unread": True}).json()[0]["id"]

    first = client.post(f"/notifications/{notification_id}/ack")
    second = client.post(f"/notifications/{notification_id}/ack")

    assert first.status_code == 200
    assert first.json()["acknowledged_at"] is not None
    assert second.json()["acknowledged_at"] == first.json()["acknowledged_at"]
    assert messages(client, unread=True) == ["rule_failed"]


def test_acknowledge_unknown_notification_returns_404(client):
    response = client.post("/notifications/999/ack")

    assert response.status_code == 404
    assert response.json()["detail"] == "Nie znaleziono takiego powiadomienia"


def test_viewer_reads_but_cannot_acknowledge(client_as, stored):
    viewer = client_as("viewer")
    notification_id = viewer.get("/notifications/").json()[0]["id"]

    assert viewer.post(f"/notifications/{notification_id}/ack").status_code == 403
    assert client_as("steward").post(f"/notifications/{notification_id}/ack").status_code == 200


def test_deleting_connection_removes_its_notifications(client, stored, session_factory):
    first, _ = stored

    client.delete(f"/connections/{first}")

    assert messages(client) == ["statistical_outlier"]
