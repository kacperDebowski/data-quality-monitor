from datetime import datetime

from celery import Celery

import models
from config import get_settings
from crypto import decrypt_connection_uri
from database import SessionLocal
from engine import build_validation_query, run_validation_query

REDIS_URL = get_settings().redis_url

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

        # 2. Budujemy i wykonujemy zapytanie SQL
        try:
            # Decrypted inside the try block so that a wrong FERNET_KEY is recorded as ERROR.
            connection_uri = decrypt_connection_uri(rule.database.connection_uri_encrypted)
            query = build_validation_query(rule)
            invalid_records_count = run_validation_query(connection_uri, query)

            # Jeśli znaleziono 0 błędów -> SUCCESS, jeśli > 0 błędów -> FAILED
            status = (
                models.ExecutionStatus.SUCCESS
                if invalid_records_count == 0
                else models.ExecutionStatus.FAILED
            )

            history_entry = models.RuleExecutionHistory(
                rule_id=rule.id,
                execution_time=datetime.utcnow(),
                status=status,
                trigger=execution_trigger,
                anomaly_count=invalid_records_count,
                error_message=None,
            )

        except Exception as query_error:
            # Jeśli np. tabela nie istnieje, jest błąd składni SQL lub baza docelowa nie odpowiada
            history_entry = models.RuleExecutionHistory(
                rule_id=rule.id,
                execution_time=datetime.utcnow(),
                status=models.ExecutionStatus.ERROR,
                trigger=execution_trigger,
                anomaly_count=None,
                error_message=str(query_error),
            )

        # 3. Zapisujemy wynik w historii
        db.add(history_entry)
        db.commit()
        db.refresh(history_entry)

        return {
            "rule_id": rule.id,
            "history_id": history_entry.id,
            "status": history_entry.status.value,
            "trigger": history_entry.trigger.value,
            "anomaly_count": history_entry.anomaly_count,
            "error_message": history_entry.error_message,
        }
    finally:
        db.close()
