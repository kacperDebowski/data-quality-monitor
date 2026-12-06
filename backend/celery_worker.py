import logging
from datetime import datetime, timedelta

from celery import Celery
from sqlalchemy import or_, select

import models
from alerts import latest_dqs, notify_dqs, notify_execution
from config import get_settings
from crypto import decrypt_connection_uri
from database import SessionLocal
from engine import evaluate_status, run_rule
from profiling import profile_table
from quality import record_snapshot
from source_db import describe_error

REDIS_URL = get_settings().redis_url
DISPATCH_PERIOD_SECONDS = 60
# next_run_at is computed from the dispatcher's own clock, which lags the Beat tick slightly;
# without a tolerance a rule due "now" would wait for the following tick (ADR-035).
DISPATCH_TOLERANCE = timedelta(seconds=DISPATCH_PERIOD_SECONDS / 2)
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
