from cryptography.fernet import Fernet

import celery_worker
import models
from crypto import encrypt_connection_uri


def add_rule(session_factory, connection_uri_encrypted: str) -> int:
    with session_factory() as db:
        connection = models.DatabaseConnection(
            name="źródło", connection_uri_encrypted=connection_uri_encrypted
        )
        rule = models.ValidationRule(
            database=connection,
            name="Brak nazwy połączenia",
            rule_type=models.RuleType.BUILT_IN,
            target_table="database_connections",
            target_column="name",
        )
        db.add(rule)
        db.commit()
        return rule.id


def test_task_decrypts_uri_and_queries_source(monkeypatch, session_factory, test_database_url):
    monkeypatch.setattr(celery_worker, "SessionLocal", session_factory)
    # The test database doubles as the source database for this rule.
    rule_id = add_rule(session_factory, encrypt_connection_uri(test_database_url))

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == models.ExecutionStatus.SUCCESS.value
    assert result["result_value"] == 0


def test_task_records_error_when_uri_cannot_be_decrypted(monkeypatch, session_factory):
    monkeypatch.setattr(celery_worker, "SessionLocal", session_factory)
    foreign_token = Fernet(Fernet.generate_key()).encrypt(b"postgresql://x/y").decode()
    rule_id = add_rule(session_factory, foreign_token)

    result = celery_worker.execute_validation_rule.run(rule_id)

    assert result["status"] == models.ExecutionStatus.ERROR.value
    assert "Nie można odszyfrować" in result["error_message"]
