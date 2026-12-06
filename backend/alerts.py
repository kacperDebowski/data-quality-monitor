"""Statistical anomaly detection and notification events (ADR-008, ADR-025, ADR-039).

Runs after an execution is committed: it fills zscore and is_outlier of the execution and adds
RULE_FAILED, STATISTICAL_OUTLIER and DQS_BELOW_THRESHOLD events for data stewards.
"""

import statistics
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import (
    DatabaseConnection,
    DqsSnapshot,
    ExecutionStatus,
    Notification,
    NotificationKind,
    RuleExecutionHistory,
    ValidationRule,
)

# Working parameters from docs/MODEL_API.md, confirmed for ADR-039.
ZSCORE_WINDOW = 20
ZSCORE_MIN_HISTORY = 5
ZSCORE_THRESHOLD = 3.0


@dataclass(frozen=True)
class Detection:
    zscore: float | None
    is_outlier: bool
    mean: float | None = None
    history_size: int = 0


def detect(value: float, history: list[float]) -> Detection:
    if len(history) < ZSCORE_MIN_HISTORY:
        return Detection(None, False, history_size=len(history))
    mean = statistics.fmean(history)
    # Sample standard deviation: the history is a sample of the rule's typical results.
    deviation = statistics.stdev(history)
    # Only a rise in the anomaly ratio is an outlier; an improvement in quality is no alarm.
    if deviation == 0:
        if value == mean:
            return Detection(0.0, False, mean, len(history))
        # Against a perfectly stable history z is infinite, so it is left empty.
        return Detection(None, value > mean, mean, len(history))
    zscore = (value - mean) / deviation
    return Detection(zscore, zscore > ZSCORE_THRESHOLD, mean, len(history))


def previous_scored(db: Session, entry: RuleExecutionHistory, limit: int | None):
    history = RuleExecutionHistory
    return db.scalars(
        select(history)
        .where(
            history.rule_id == entry.rule_id,
            history.id != entry.id,
            history.execution_time <= entry.execution_time,
            history.status != ExecutionStatus.ERROR,
            history.anomaly_ratio.is_not(None),
        )
        .order_by(history.execution_time.desc(), history.id.desc())
        .limit(limit)
    ).all()


def percent(value: float) -> str:
    return f"{value * 100:.2f}".replace(".", ",") + "%"


def notify_execution(
    db: Session, rule: ValidationRule, entry: RuleExecutionHistory
) -> list[Notification]:
    """Sets zscore and is_outlier of a scored execution and adds its notifications."""
    if entry.status == ExecutionStatus.ERROR or entry.anomaly_ratio is None:
        return []

    previous = previous_scored(db, entry, ZSCORE_WINDOW)
    detection = detect(entry.anomaly_ratio, [item.anomaly_ratio for item in previous])
    entry.zscore, entry.is_outlier = detection.zscore, detection.is_outlier

    notifications = []
    # A new rule failing at once alerts too; repeated failures in a row do not (ADR-039).
    if entry.status == ExecutionStatus.FAILED and (
        not previous or previous[0].status == ExecutionStatus.SUCCESS
    ):
        notifications.append(
            Notification(
                database_id=rule.database_id,
                rule_id=rule.id,
                kind=NotificationKind.RULE_FAILED,
                message=(
                    f"Reguła „{rule.name}” nie przeszła: odsetek anomalii "
                    f"{percent(entry.anomaly_ratio)} przekracza próg "
                    f"{percent(rule.max_anomaly_ratio)}."
                ),
            )
        )
    if detection.is_outlier:
        deviation = (
            f"z-score {detection.zscore:.2f}".replace(".", ",")
            if detection.zscore is not None
            else "odchylenie od stałej historii"
        )
        notifications.append(
            Notification(
                database_id=rule.database_id,
                rule_id=rule.id,
                kind=NotificationKind.STATISTICAL_OUTLIER,
                message=(
                    f"Nietypowy wynik reguły „{rule.name}”: odsetek anomalii "
                    f"{percent(entry.anomaly_ratio)} przy średniej {percent(detection.mean)} "
                    f"z {detection.history_size} poprzednich wykonań ({deviation})."
                ),
            )
        )
    db.add_all(notifications)
    db.commit()
    return notifications


def latest_dqs(db: Session, database_id: int) -> float | None:
    snapshot = DqsSnapshot
    return db.scalar(
        select(snapshot.dqs)
        .where(snapshot.database_id == database_id)
        .order_by(snapshot.computed_at.desc(), snapshot.id.desc())
        .limit(1)
    )


def notify_dqs(
    db: Session,
    connection: DatabaseConnection,
    snapshot: DqsSnapshot,
    previous_dqs: float | None,
) -> Notification | None:
    """Alerts when DQS crosses below the threshold; staying below does not alert again."""
    threshold = connection.dqs_alert_threshold
    if threshold is None or snapshot.dqs >= threshold:
        return None
    if previous_dqs is not None and previous_dqs < threshold:
        return None
    notification = Notification(
        database_id=connection.id,
        kind=NotificationKind.DQS_BELOW_THRESHOLD,
        message=(
            f"Data Quality Score bazy „{connection.name}” spadł do {percent(snapshot.dqs)}, "
            f"poniżej progu {percent(threshold)}."
        ),
    )
    db.add(notification)
    db.commit()
    return notification
