from datetime import datetime, timedelta

import pytest

import celery_worker
import models
from alerts import (
    ZSCORE_MIN_HISTORY,
    ZSCORE_WINDOW,
    detect,
    latest_dqs,
    notify_dqs,
    notify_execution,
    percent,
)
from crypto import encrypt_connection_uri

START = datetime(2026, 1, 1)
Status = models.ExecutionStatus


# --- z-score ---


def test_no_detection_with_short_history():
    result = detect(0.9, [0.1] * (ZSCORE_MIN_HISTORY - 1))

    assert (result.zscore, result.is_outlier) == (None, False)


def test_value_within_threshold_is_not_an_outlier():
    result = detect(0.12, [0.1, 0.12, 0.08, 0.11, 0.09])

    assert result.zscore == pytest.approx(1.2649, abs=1e-4)
    assert result.is_outlier is False


def test_rise_beyond_threshold_is_an_outlier():
    result = detect(0.5, [0.1, 0.12, 0.08, 0.11, 0.09])

    assert result.zscore > 3
    assert result.is_outlier is True


def test_drop_below_mean_is_not_an_outlier():
    # An improvement in quality is no alarm, however far it is from the mean.
    result = detect(0.0, [0.1, 0.12, 0.08, 0.11, 0.09])

    assert result.zscore < -3
    assert result.is_outlier is False


def test_rise_against_stable_history_is_an_outlier():
    result = detect(0.2, [0.0] * ZSCORE_MIN_HISTORY)

    assert (result.zscore, result.is_outlier, result.mean) == (None, True, 0.0)


def test_drop_against_stable_history_is_not_an_outlier():
    result = detect(0.0, [0.2] * ZSCORE_MIN_HISTORY)

    assert (result.zscore, result.is_outlier, result.mean) == (None, False, 0.2)


def test_unchanged_stable_history_has_zero_zscore():
    assert detect(0.0, [0.0] * ZSCORE_MIN_HISTORY).zscore == 0.0


# --- Execution notifications ---


@pytest.fixture
def rule(session_factory):
    db = session_factory()
    connection = models.DatabaseConnection(name="Sklep", connection_uri_encrypted="x")
    rule = models.ValidationRule(
        database=connection,
        name="Brakujące e-maile",
        rule_type=models.RuleType.BUILT_IN,
        check_type=models.CheckType.NULL_CHECK,
        dimension=models.QualityDimension.COMPLETENESS,
        target_table="dq_source.customers",
        target_column="email",
        max_anomaly_ratio=0.1,
    )
    db.add(rule)
    db.commit()
    yield db, rule
    db.close()


def add_execution(db, rule, status, ratio, minutes):
    entry = models.RuleExecutionHistory(
        rule_id=rule.id,
        execution_time=START + timedelta(minutes=minutes),
        status=status,
        anomaly_ratio=None if status == Status.ERROR else ratio,
        anomaly_count=None if status == Status.ERROR else 1,
        rows_scanned=None if status == Status.ERROR else 10,
    )
    db.add(entry)
    db.commit()
    return entry


def kinds(notifications):
    return [notification.kind for notification in notifications]


def test_first_failed_execution_alerts(rule):
    db, rule = rule
    entry = add_execution(db, rule, Status.FAILED, 0.25, 0)

    [notification] = notify_execution(db, rule, entry)

    assert notification.kind == models.NotificationKind.RULE_FAILED
    assert (notification.database_id, notification.rule_id) == (rule.database_id, rule.id)
    assert notification.message == (
        "Reguła „Brakujące e-maile” nie przeszła: odsetek anomalii 25,00% przekracza próg 10,00%."
    )


@pytest.mark.parametrize(
    ("history", "alerts"),
    [
        ([Status.SUCCESS], True),
        ([Status.FAILED], False),
        ([Status.SUCCESS, Status.ERROR], True),
        ([Status.FAILED, Status.ERROR], False),
    ],
    ids=["after-success", "repeated", "success-then-error", "failed-then-error"],
)
def test_rule_failed_alerts_only_on_transition(rule, history, alerts):
    db, rule = rule
    for minutes, status in enumerate(history):
        add_execution(db, rule, status, 0.05 if status == Status.SUCCESS else 0.25, minutes)
    entry = add_execution(db, rule, Status.FAILED, 0.25, len(history))

    assert kinds(notify_execution(db, rule, entry)) == (
        [models.NotificationKind.RULE_FAILED] if alerts else []
    )


def test_success_does_not_alert(rule):
    db, rule = rule
    entry = add_execution(db, rule, Status.SUCCESS, 0.05, 0)

    assert notify_execution(db, rule, entry) == []
    assert (entry.zscore, entry.is_outlier) == (None, False)


def test_error_execution_is_skipped(rule):
    db, rule = rule
    for minutes in range(ZSCORE_MIN_HISTORY):
        add_execution(db, rule, Status.SUCCESS, 0.0, minutes)
    entry = add_execution(db, rule, Status.ERROR, None, 10)

    assert notify_execution(db, rule, entry) == []
    assert (entry.zscore, entry.is_outlier) == (None, False)


def test_outlier_is_stored_and_notified(rule, session_factory):
    db, rule = rule
    for minutes, ratio in enumerate([0.01, 0.02, 0.01, 0.02, 0.01]):
        add_execution(db, rule, Status.SUCCESS, ratio, minutes)
    entry = add_execution(db, rule, Status.SUCCESS, 0.09, 10)

    [notification] = notify_execution(db, rule, entry)

    assert notification.kind == models.NotificationKind.STATISTICAL_OUTLIER
    assert notification.message.startswith(
        "Nietypowy wynik reguły „Brakujące e-maile”: odsetek anomalii 9,00% przy średniej 1,40% "
        "z 5 poprzednich wykonań (z-score "
    )
    with session_factory() as other:
        stored = other.get(models.RuleExecutionHistory, entry.id)
        assert stored.is_outlier is True
        assert stored.zscore > 3


def test_failure_and_outlier_alert_together(rule):
    db, rule = rule
    for minutes in range(ZSCORE_MIN_HISTORY):
        add_execution(db, rule, Status.SUCCESS, 0.0, minutes)
    entry = add_execution(db, rule, Status.FAILED, 0.5, 10)

    notifications = notify_execution(db, rule, entry)

    assert kinds(notifications) == [
        models.NotificationKind.RULE_FAILED,
        models.NotificationKind.STATISTICAL_OUTLIER,
    ]
    assert notifications[1].message.endswith("(odchylenie od stałej historii).")


def test_history_window_uses_latest_executions_only(rule):
    db, rule = rule
    for minutes in range(5):
        add_execution(db, rule, Status.SUCCESS, 0.9, minutes)
    for minutes in range(5, 5 + ZSCORE_WINDOW):
        add_execution(db, rule, Status.SUCCESS, 0.0, minutes)
    entry = add_execution(db, rule, Status.SUCCESS, 0.0, 100)

    notify_execution(db, rule, entry)

    # The older 0.9 results fall outside the window, so the history is stable and unchanged.
    assert (entry.zscore, entry.is_outlier) == (0.0, False)


# --- DQS threshold ---


def snapshot(db, connection, dqs, minutes=0):
    item = models.DqsSnapshot(
        database_id=connection.id,
        dqs=dqs,
        dimension_scores={},
        computed_at=START + timedelta(minutes=minutes),
    )
    db.add(item)
    db.commit()
    return item


@pytest.mark.parametrize(
    ("threshold", "previous", "current", "alerts"),
    [
        (None, None, 0.1, False),
        (0.9, None, 0.8, True),
        (0.9, 0.95, 0.8, True),
        (0.9, 0.85, 0.8, False),
        (0.9, 0.85, 0.9, False),
        (0.9, 0.9, 0.95, False),
    ],
    ids=["disabled", "first-below", "crossing", "still-below", "at-threshold", "above"],
)
def test_dqs_alert_on_crossing_below_threshold(rule, threshold, previous, current, alerts):
    db, rule = rule
    connection = rule.database
    connection.dqs_alert_threshold = threshold
    db.commit()

    notification = notify_dqs(db, connection, snapshot(db, connection, current), previous)

    assert (notification is not None) == alerts
    if alerts:
        assert notification.kind == models.NotificationKind.DQS_BELOW_THRESHOLD
        assert notification.rule_id is None
        assert notification.message == (
            f"Data Quality Score bazy „Sklep” spadł do {percent(current)}, "
            f"poniżej progu {percent(threshold)}."
        )


def test_percent_uses_polish_decimal_comma():
    assert percent(0.8) == "80,00%"


def test_latest_dqs(rule):
    db, rule = rule
    assert latest_dqs(db, rule.database_id) is None
    snapshot(db, rule.database, 0.5, minutes=1)
    snapshot(db, rule.database, 0.7, minutes=0)

    assert latest_dqs(db, rule.database_id) == 0.5


# --- Worker integration ---


def test_worker_records_detection_and_notifications(
    monkeypatch, session_factory, source_database_url
):
    monkeypatch.setattr(celery_worker, "SessionLocal", session_factory)
    with session_factory() as db:
        connection = models.DatabaseConnection(
            name="Sklep",
            connection_uri_encrypted=encrypt_connection_uri(source_database_url),
            dqs_alert_threshold=0.95,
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
        db.add(rule)
        db.commit()
        rule_id = rule.id

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == "failed"
    assert (result["zscore"], result["is_outlier"]) == (None, False)
    assert result["notifications"] == ["rule_failed", "dqs_below_threshold"]
    with session_factory() as db:
        assert db.query(models.Notification).count() == 2

    # A repeated identical failure: no new RULE_FAILED and DQS stays below the threshold.
    assert celery_worker.execute_validation_rule.run(rule_id)["notifications"] == []
