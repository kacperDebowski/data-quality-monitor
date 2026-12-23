import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text

import celery_worker
import models
from config import get_settings
from crypto import encrypt_connection_uri
from source_db import CONNECTION_FAILED_MESSAGE


@pytest.fixture(autouse=True)
def worker_session(monkeypatch, session_factory):
    monkeypatch.setattr(celery_worker, "SessionLocal", session_factory)


def add_rule(
    session_factory,
    connection_uri_encrypted: str,
    max_anomaly_ratio: float = 0.0,
    target_table: str = "dq_source.customers",
) -> int:
    with session_factory() as db:
        connection = models.DatabaseConnection(
            name="źródło", connection_uri_encrypted=connection_uri_encrypted
        )
        rule = models.ValidationRule(
            database=connection,
            name="Brakujące e-maile",
            rule_type=models.RuleType.BUILT_IN,
            check_type=models.CheckType.NULL_CHECK,
            dimension=models.QualityDimension.COMPLETENESS,
            target_table=target_table,
            target_column="email",
            max_anomaly_ratio=max_anomaly_ratio,
        )
        db.add(rule)
        db.commit()
        return rule.id


def test_task_records_full_result_within_threshold(session_factory, source_database_url):
    rule_id = add_rule(session_factory, encrypt_connection_uri(source_database_url), 0.2)

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == models.ExecutionStatus.SUCCESS.value
    assert result["trigger"] == models.ExecutionTrigger.MANUAL.value
    with session_factory() as db:
        entry = db.get(models.RuleExecutionHistory, result["history_id"])
        assert (entry.anomaly_count, entry.rows_scanned) == (1, 6)
        assert entry.anomaly_ratio == pytest.approx(1 / 6)
        assert entry.duration_ms >= 0
        assert entry.error_message is None


def test_task_fails_when_ratio_exceeds_threshold(session_factory, source_database_url):
    rule_id = add_rule(session_factory, encrypt_connection_uri(source_database_url), 0.1)

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == models.ExecutionStatus.FAILED.value
    assert result["anomaly_count"] == 1


def test_task_records_scheduled_trigger(session_factory, source_database_url):
    rule_id = add_rule(session_factory, encrypt_connection_uri(source_database_url))

    result = celery_worker.execute_validation_rule.run(
        rule_id, models.ExecutionTrigger.SCHEDULED.value
    )

    with session_factory() as db:
        entry = db.get(models.RuleExecutionHistory, result["history_id"])
        assert entry.trigger == models.ExecutionTrigger.SCHEDULED


def test_task_records_error_when_uri_cannot_be_decrypted(session_factory):
    foreign_token = Fernet(Fernet.generate_key()).encrypt(b"postgresql://x/y").decode()
    rule_id = add_rule(session_factory, foreign_token)

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == models.ExecutionStatus.ERROR.value
    assert "Nie można odszyfrować" in result["error_message"]


def test_task_records_source_error_without_result(session_factory, source_database_url):
    rule_id = add_rule(
        session_factory,
        encrypt_connection_uri(source_database_url),
        target_table="dq_source.missing",
    )

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == models.ExecutionStatus.ERROR.value
    assert "dq_source.missing nie istnieje w bazie źródłowej" in result["error_message"]
    assert (result["anomaly_count"], result["rows_scanned"], result["anomaly_ratio"]) == (
        None,
        None,
        None,
    )


def test_task_records_source_sql_error_in_polish(session_factory, source_database_url):
    rule_id = add_rule(session_factory, encrypt_connection_uri(source_database_url))
    with session_factory() as db:
        rule = db.get(models.ValidationRule, rule_id)
        rule.rule_type, rule.check_type, rule.target_column = models.RuleType.CUSTOM_SQL, None, None
        rule.custom_sql = "SELECT COUNT(agee) FROM dq_source.customers"
        db.commit()

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == models.ExecutionStatus.ERROR.value
    assert result["error_message"] == (
        "Błąd bazy źródłowej: kolumna „agee” nie istnieje (SQLSTATE 42703)."
    )


@pytest.mark.parametrize(
    ("sql", "status", "error_message"),
    [
        (
            """SELECT COUNT(*) FROM dq_source.customers WHERE '{"a":true}'::jsonb ? 'a'""",
            models.ExecutionStatus.ERROR.value,
            "Zapytanie custom_sql zawiera dwukropek bezpośrednio przed nazwą (np. „:true”), "
            "który jest traktowany jako parametr zapytania. Zapisz go jako „\\:” albo oddziel go "
            "spacją od nazwy.",
        ),
        (
            """SELECT COUNT(*) FROM dq_source.customers WHERE '{"a"\\:true}'::jsonb ? 'b'""",
            models.ExecutionStatus.SUCCESS.value,
            None,
        ),
    ],
    ids=["bind-parameter", "escaped"],
)
def test_task_handles_colon_before_a_name(
    session_factory, source_database_url, sql, status, error_message
):
    # A rule created before the validation of ADR-047 may still hold such a query.
    rule_id = add_rule(session_factory, encrypt_connection_uri(source_database_url))
    with session_factory() as db:
        rule = db.get(models.ValidationRule, rule_id)
        rule.rule_type, rule.check_type, rule.target_column = models.RuleType.CUSTOM_SQL, None, None
        rule.custom_sql = sql
        db.commit()

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == status
    assert result.get("error_message") == error_message


def test_task_records_dqs_snapshot(session_factory, source_database_url):
    rule_id = add_rule(session_factory, encrypt_connection_uri(source_database_url), 0.2)

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["dqs"] == pytest.approx(5 / 6)
    with session_factory() as db:
        [snapshot] = db.query(models.DqsSnapshot).all()
        assert snapshot.dqs == pytest.approx(5 / 6)
        assert snapshot.dimension_scores == pytest.approx({"completeness": 5 / 6})


# Error scenarios of docs/TESTS.md (B1 to B3): the execution is stored as ERROR with a Polish
# message, without a result, and stays out of the DQS (ADR-022).
def assert_error_outside_dqs(session_factory, result, message):
    assert result["status"] == models.ExecutionStatus.ERROR.value
    assert result["error_message"] == message
    assert result["dqs"] is None
    with session_factory() as db:
        [entry] = db.query(models.RuleExecutionHistory).all()
        assert (entry.anomaly_count, entry.rows_scanned, entry.anomaly_ratio) == (None, None, None)
        assert db.query(models.DqsSnapshot).count() == 0


def test_task_records_unreachable_source_as_error(session_factory):
    rule_id = add_rule(session_factory, encrypt_connection_uri("postgresql://u:p@127.0.0.1:1/db"))

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert_error_outside_dqs(session_factory, result, CONNECTION_FAILED_MESSAGE)


def test_task_records_statement_timeout_as_error(session_factory, source_database_url, monkeypatch):
    monkeypatch.setattr(get_settings(), "source_statement_timeout_seconds", 1)
    rule_id = add_rule(session_factory, encrypt_connection_uri(source_database_url))
    with session_factory() as db:
        rule = db.get(models.ValidationRule, rule_id)
        rule.rule_type, rule.check_type, rule.target_column = models.RuleType.CUSTOM_SQL, None, None
        rule.custom_sql = "SELECT COUNT(*) FROM pg_sleep(3)"
        db.commit()

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert_error_outside_dqs(
        session_factory,
        result,
        "Błąd bazy źródłowej: zapytanie przekroczyło limit czasu wykonania (statement_timeout) "
        "i zostało przerwane (SQLSTATE 57014).",
    )


@pytest.fixture
def droppable_table(source_database_url):
    engine = create_engine(source_database_url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE dq_source.leads (id int PRIMARY KEY, email text)"))
        connection.execute(text("INSERT INTO dq_source.leads VALUES (1, 'a@x.pl'), (2, NULL)"))
    yield engine
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE dq_source.leads"))
    engine.dispose()


def test_task_records_column_dropped_after_rule_creation(
    session_factory, source_database_url, droppable_table
):
    rule_id = add_rule(
        session_factory, encrypt_connection_uri(source_database_url), target_table="dq_source.leads"
    )
    assert celery_worker.execute_validation_rule.run(rule_id)["status"] == "failed"
    with droppable_table.begin() as connection:
        connection.execute(text("ALTER TABLE dq_source.leads DROP COLUMN email"))

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == models.ExecutionStatus.ERROR.value
    assert result["error_message"] == "Kolumna email nie istnieje w tabeli dq_source.leads."
    with session_factory() as db:
        statuses = [
            entry.status
            for entry in db.query(models.RuleExecutionHistory).order_by(
                models.RuleExecutionHistory.id
            )
        ]
        assert statuses == [models.ExecutionStatus.FAILED, models.ExecutionStatus.ERROR]
    # The DQS keeps the last scored execution; the ERROR one does not replace it (ADR-022).
    assert result["dqs"] == pytest.approx(1 / 2)
