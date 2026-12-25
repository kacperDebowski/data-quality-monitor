import logging
from datetime import datetime, timedelta

from celery import Celery
from sqlalchemy import or_, select

import models
from alerts import latest_dqs, notify_dqs, notify_execution, pending_delivery_ids
from config import get_settings
from crypto import decrypt_connection_uri, decrypt_text
from database import SessionLocal
from engine import evaluate_status, run_rule
from profiling import profile_table
from quality import record_snapshot
from source_db import UserFacingError, describe_error
from webhooks import build_payload, encode_payload, send_webhook

REDIS_URL = get_settings().redis_url
DISPATCH_PERIOD_SECONDS = 60
# next_run_at is computed from the dispatcher's own clock, which lags the Beat tick slightly;
# without a tolerance a rule due "now" would wait for the following tick (ADR-035).
DISPATCH_TOLERANCE = timedelta(seconds=DISPATCH_PERIOD_SECONDS / 2)
# Delays before the 2nd and 3rd delivery attempt (ADR-046: at most 3 attempts, growing delay).
DELIVERY_RETRY_DELAYS_SECONDS = (10, 60)
QUEUE_FAILED_MESSAGE = "Nie udało się zakolejkować wysyłki; ponów dostawę."
QUEUE_UNAVAILABLE_MESSAGE = (
    "Kolejka zadań jest niedostępna. Zlecenie nie zostało przyjęte; spróbuj ponownie za chwilę."
)
logger = logging.getLogger(__name__)

celery_app = Celery("data_quality_tasks", broker=REDIS_URL, backend=REDIS_URL)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "dispatch-scheduled-rules": {
            "task": "dispatch_scheduled_rules",
            "schedule": float(DISPATCH_PERIOD_SECONDS),
        },
    },
)


def first_run_at(rule: models.ValidationRule) -> datetime | None:
    """Due at the next dispatcher tick for an active scheduled rule, otherwise unscheduled."""
    if rule.is_active and rule.interval_minutes:
        return models.utc_now()
    return None


def next_run_after(previous: datetime | None, interval_minutes: int, now: datetime) -> datetime:
    step = timedelta(minutes=interval_minutes)
    candidate = (previous or now) + step
    # After downtime the missed runs are skipped instead of being queued one per minute.
    return candidate if candidate > now else now + step


@celery_app.task(name="dispatch_scheduled_rules")
def dispatch_scheduled_rules() -> list[int]:
    """Queues active rules whose next run is due and moves their next run forward (ADR-024)."""
    db = SessionLocal()
    try:
        now = models.utc_now()
        rule = models.ValidationRule
        due_rules = db.scalars(
            select(rule)
            .where(
                rule.is_active.is_(True),
                rule.interval_minutes.is_not(None),
                # NULL covers rules scheduled outside the API, e.g. by a migration.
                or_(rule.next_run_at.is_(None), rule.next_run_at <= now + DISPATCH_TOLERANCE),
            )
            .order_by(rule.id)
            # A concurrent dispatcher run (e.g. a backlog after worker downtime) skips these rows.
            .with_for_update(skip_locked=True)
        ).all()
        for due_rule in due_rules:
            due_rule.next_run_at = next_run_after(
                due_rule.next_run_at, due_rule.interval_minutes, now
            )
        db.commit()
        rule_ids = [due_rule.id for due_rule in due_rules]
    finally:
        db.close()

    # Queued only after the commit, so a failed commit cannot lead to duplicate runs.
    for rule_id in rule_ids:
        execute_validation_rule.delay(rule_id, models.ExecutionTrigger.SCHEDULED.value)
    return rule_ids


@celery_app.task(name="execute_validation_rule")
def execute_validation_rule(rule_id: int, trigger: str = models.ExecutionTrigger.MANUAL.value):
    """Runs a rule against its source database and stores the result in the history."""
    db = SessionLocal()
    try:
        rule = db.query(models.ValidationRule).filter(models.ValidationRule.id == rule_id).first()
        if not rule:
            return {"status": "error", "message": f"Reguła o ID {rule_id} nie istnieje."}

        # Celery serializes arguments as JSON, so the trigger arrives as the enum value.
        execution_trigger = models.ExecutionTrigger(trigger)

        execution_time = models.utc_now()
        try:
            # Decrypted inside the try block so that a wrong FERNET_KEY is recorded as ERROR.
            connection_uri = decrypt_connection_uri(rule.database.connection_uri_encrypted)
            result = run_rule(connection_uri, rule)
            history_entry = models.RuleExecutionHistory(
                rule_id=rule.id,
                execution_time=execution_time,
                status=evaluate_status(result.anomaly_ratio, rule.max_anomaly_ratio),
                trigger=execution_trigger,
                anomaly_count=result.anomaly_count,
                rows_scanned=result.rows_scanned,
                duration_ms=result.duration_ms,
                anomaly_ratio=result.anomaly_ratio,
            )
        except Exception as error:
            # Any failure (missing table, SQL error, unreachable source) is stored, not raised,
            # so the history shows why the rule could not be evaluated.
            history_entry = models.RuleExecutionHistory(
                rule_id=rule.id,
                execution_time=execution_time,
                status=models.ExecutionStatus.ERROR,
                trigger=execution_trigger,
                error_message=describe_error(error),
            )

        db.add(history_entry)
        db.commit()
        db.refresh(history_entry)

        # The execution is already committed; failures of the steps below are logged and must
        # not hide its result.
        notifications = []
        try:
            notifications = notify_execution(db, rule, history_entry)
        except Exception:
            db.rollback()
            logger.exception("Failed to evaluate alerts for execution %s", history_entry.id)

        snapshot = None
        try:
            previous_dqs = latest_dqs(db, rule.database_id)
            snapshot = record_snapshot(db, rule.database_id)
            if snapshot:
                dqs_alert = notify_dqs(db, rule.database, snapshot, previous_dqs)
                notifications += [dqs_alert] if dqs_alert else []
        except Exception:
            db.rollback()
            logger.exception("Failed to record DQS snapshot for database %s", rule.database_id)

        queue_deliveries(db, notifications)

        return {
            "rule_id": rule.id,
            "history_id": history_entry.id,
            "status": history_entry.status.value,
            "trigger": history_entry.trigger.value,
            "anomaly_count": history_entry.anomaly_count,
            "rows_scanned": history_entry.rows_scanned,
            "anomaly_ratio": history_entry.anomaly_ratio,
            "duration_ms": history_entry.duration_ms,
            "error_message": history_entry.error_message,
            "zscore": history_entry.zscore,
            "is_outlier": history_entry.is_outlier,
            "dqs": snapshot.dqs if snapshot else None,
            "notifications": [notification.kind.value for notification in notifications],
        }
    finally:
        db.close()


@celery_app.task(name="profile_source_table")
def profile_source_table(database_id: int, table: str, column: str | None = None):
    """Profiles a source table (or one column) and stores one result per column."""
    db = SessionLocal()
    try:
        connection = db.get(models.DatabaseConnection, database_id)
        if not connection:
            return {"status": "error", "message": f"Połączenie o ID {database_id} nie istnieje."}
        try:
            # Decrypted inside the try block, like rule executions, so a wrong key is reported.
            connection_uri = decrypt_connection_uri(connection.connection_uri_encrypted)
            profiles = profile_table(connection_uri, table, column)
        except Exception as error:
            # The model has no status field, so a failed run leaves no rows and is only logged.
            logger.warning("Profiling of %s on database %s failed: %s", table, database_id, error)
            return {"status": "error", "message": describe_error(error)}

        profiled_at = models.utc_now()
        db.add_all(
            models.ProfilingResult(
                database_id=database_id,
                profiled_at=profiled_at,
                target_table=profile.target_table,
                target_column=profile.target_column,
                row_count=profile.row_count,
                null_count=profile.null_count,
                distinct_count=profile.distinct_count,
                min_value=profile.min_value,
                max_value=profile.max_value,
                value_distribution=profile.value_distribution,
                duration_ms=profile.duration_ms,
            )
            for profile in profiles
        )
        db.commit()
        return {
            "status": "success",
            "target_table": profiles[0].target_table if profiles else table,
            "columns": [profile.target_column for profile in profiles],
        }
    finally:
        db.close()


def queue_deliveries(db, notifications: list[models.Notification]) -> None:
    """Queues the deliveries of committed notifications; failures never affect the execution."""
    try:
        delivery_ids = pending_delivery_ids(db, notifications)
    except Exception:
        db.rollback()
        logger.exception("Failed to read webhook deliveries")
        return
    for delivery_id in delivery_ids:
        queue_delivery(db, delivery_id)


# Publishing from an API request fails fast: with Redis down, the result subscription of the Redis
# backend retries for about a minute, and nobody reads this task's result; one broker retry is
# enough.
FAST_PUBLISH_OPTIONS = {
    "ignore_result": True,
    "retry_policy": {
        "max_retries": 1,
        "interval_start": 0,
        "interval_step": 0.2,
        "interval_max": 0.2,
    },
}


class QueueUnavailableError(Exception):
    """The broker refused a task queued from an API request."""


def publish_from_request(task, *args):
    """Queues a task for an API request; raises QueueUnavailableError when the broker is down."""
    try:
        return task.apply_async(args, **FAST_PUBLISH_OPTIONS)
    except Exception as error:
        logger.exception("Failed to queue task %s", task.name)
        raise QueueUnavailableError from error


def queue_delivery(db, delivery_id: int, fail_fast: bool = False) -> bool:
    """Queues one committed delivery; False when the broker refused it."""
    try:
        if fail_fast:
            deliver_notification.apply_async((delivery_id,), **FAST_PUBLISH_OPTIONS)
        else:
            deliver_notification.delay(delivery_id)
        return True
    except Exception:
        logger.exception("Failed to queue webhook delivery %s", delivery_id)
    # Marked FAILED instead of staying PENDING forever, so a steward can retry it.
    delivery = db.get(models.NotificationDelivery, delivery_id)
    if delivery is not None:
        delivery.status = models.DeliveryStatus.FAILED
        delivery.error_message = QUEUE_FAILED_MESSAGE
        db.commit()
    return False


def finish_delivery(delivery: models.NotificationDelivery, status, message: str | None) -> None:
    delivery.status = status
    delivery.error_message = message
    if status == models.DeliveryStatus.SENT:
        delivery.delivered_at = delivery.last_attempt_at


@celery_app.task(
    name="deliver_notification", bind=True, max_retries=len(DELIVERY_RETRY_DELAYS_SECONDS)
)
def deliver_notification(self, delivery_id: int):
    """Sends one notification to one webhook; retries go back to the queue with a countdown.

    No sleep happens here: with --pool=solo (ADR-004) the only worker thread stays free for other
    tasks while a retry waits in the broker.
    """
    db = SessionLocal()
    try:
        delivery = db.get(models.NotificationDelivery, delivery_id)
        if delivery is None or delivery.status != models.DeliveryStatus.PENDING:
            return {"delivery_id": delivery_id, "status": "skipped"}

        settings = get_settings()
        now = models.utc_now()
        delivery.attempts += 1
        delivery.last_attempt_at = now
        channel = delivery.channel
        if not channel.is_active:
            finish_delivery(delivery, models.DeliveryStatus.FAILED, "Kanał jest nieaktywny.")
            db.commit()
            return {"delivery_id": delivery_id, "status": delivery.status.value}
        try:
            url = decrypt_text(channel.url_encrypted, "adresu kanału")
            secret = decrypt_text(channel.secret_encrypted, "sekretu kanału")
        except UserFacingError as error:
            finish_delivery(delivery, models.DeliveryStatus.FAILED, str(error))
            db.commit()
            return {"delivery_id": delivery_id, "status": delivery.status.value}

        payload = build_payload(delivery.notification, settings.app_base_url, now)
        result = send_webhook(
            url,
            secret,
            encode_payload(payload),
            {"X-DQM-Event": payload["kind"], "X-DQM-Delivery": str(delivery.id)},
            settings.webhook_allow_private_targets,
        )
        retries = self.request.retries or 0
        if result.ok:
            finish_delivery(delivery, models.DeliveryStatus.SENT, None)
        elif result.retryable and retries < len(DELIVERY_RETRY_DELAYS_SECONDS):
            # Stays PENDING with the last error visible until the next attempt.
            delivery.error_message = result.message
            db.commit()
            raise self.retry(countdown=DELIVERY_RETRY_DELAYS_SECONDS[retries])
        else:
            finish_delivery(delivery, models.DeliveryStatus.FAILED, result.message)
        db.commit()
        return {
            "delivery_id": delivery_id,
            "status": delivery.status.value,
            "attempts": delivery.attempts,
            "status_code": result.status_code,
        }
    finally:
        db.close()
