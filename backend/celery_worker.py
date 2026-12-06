import logging

from celery import Celery

import models
from config import get_settings
from crypto import decrypt_connection_uri
from database import SessionLocal
from engine import evaluate_status, run_rule
from quality import record_snapshot
from source_db import describe_error

REDIS_URL = get_settings().redis_url
logger = logging.getLogger(__name__)

celery_app = Celery("data_quality_tasks", broker=REDIS_URL, backend=REDIS_URL)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)


@celery_app.task(name="execute_validation_rule")
def execute_validation_rule(rule_id: int, trigger: str = models.ExecutionTrigger.MANUAL.value):
    """
    Zadanie Celery: pobiera regułę z bazy, wykonuje zapytanie na bazie docelowej
    i zapisuje wynik w tabeli RuleExecutionHistory.
    """
    db = SessionLocal()
    try:
        # 1. Pobieramy regułę z naszej bazy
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

        # 3. Zapisujemy wynik w historii
        db.add(history_entry)
        db.commit()
        db.refresh(history_entry)

        # The execution is already committed; a snapshot failure must not hide its result.
        snapshot = None
        try:
            snapshot = record_snapshot(db, rule.database_id)
        except Exception:
            db.rollback()
            logger.exception("Nie udało się zapisać DQS dla bazy %s", rule.database_id)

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
            "dqs": snapshot.dqs if snapshot else None,
        }
    finally:
        db.close()
