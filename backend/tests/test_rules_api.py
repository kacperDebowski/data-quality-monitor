import pytest
from sqlalchemy.exc import DatabaseError

import models

URI = "postgresql+pg8000://reader:s3cret@127.0.0.1:5433/source_db"


@pytest.fixture
def database_id(client):
    response = client.post("/connections/", json={"name": "źródło", "connection_uri": URI})
    return response.json()["id"]


def rule_payload(database_id, **overrides):
    payload = {
        "database_id": database_id,
        "name": "Brakujące e-maile",
        "target_table": "customers",
        "target_column": "email",
        "check_type": "null_check",
    }
    payload.update(overrides)
    return payload


def create_rule(client, database_id, **overrides):
    return client.post("/rules/", json=rule_payload(database_id, **overrides))


def test_create_built_in_rule_with_defaults(client, database_id):
    response = create_rule(client, database_id)

    assert response.status_code == 200
    body = response.json()
    assert body["rule_type"] == "built_in"
    assert body["check_type"] == "null_check"
    assert body["dimension"] == "completeness"
    assert body["parameters"] == {}
    assert body["max_anomaly_ratio"] == 0
    assert body["weight"] == 1
    assert body["interval_minutes"] is None
    assert body["is_active"] is True
    assert body["next_run_at"] is None


@pytest.mark.parametrize(
    ("check_type", "dimension"),
    [("null_check", "completeness"), ("duplicate", "uniqueness")],
)
def test_dimension_defaults_from_check_type(client, database_id, check_type, dimension):
    response = create_rule(client, database_id, check_type=check_type)

    assert response.json()["dimension"] == dimension


def test_regex_rule_defaults_to_format_and_keeps_pattern(client, database_id):
    response = create_rule(
        client, database_id, check_type="regex", parameters={"pattern": "^[^@]+@[^@]+$"}
    )

    assert response.status_code == 200
    assert response.json()["dimension"] == "format"
    assert response.json()["parameters"] == {"pattern": "^[^@]+@[^@]+$"}


def test_default_dimension_can_be_overridden(client, database_id):
    response = create_rule(client, database_id, dimension="consistency")

    assert response.json()["dimension"] == "consistency"


@pytest.mark.parametrize(
    ("check_type", "parameters"),
    [
        ("range", {"min": 0, "max": 150}),
        ("foreign_key", {"ref_table": "countries", "ref_column": "code"}),
    ],
)
def test_range_and_foreign_key_require_explicit_dimension(
    client, database_id, check_type, parameters
):
    without_dimension = create_rule(
        client, database_id, check_type=check_type, parameters=parameters
    )
    with_dimension = create_rule(
        client, database_id, check_type=check_type, parameters=parameters, dimension="consistency"
    )

    assert without_dimension.status_code == 422
    assert "należy wybrać wymiar jakości" in without_dimension.text
    assert with_dimension.status_code == 200


def test_range_parameters_keep_open_bound(client, database_id):
    response = create_rule(
        client, database_id, check_type="range", parameters={"min": 18}, dimension="consistency"
    )

    assert response.json()["parameters"] == {"min": 18, "max": None}


@pytest.mark.parametrize(
    ("check_type", "parameters", "message"),
    [
        ("regex", {}, "pattern: pole wymagane"),
        ("regex", {"pattern": "x", "flags": "i"}, "flags: niedozwolone pole"),
        ("range", {}, "co najmniej jednej granicy"),
        ("range", {"min": 10, "max": 1}, "nie może być większa"),
        ("foreign_key", {"ref_table": "countries"}, "ref_column: pole wymagane"),
        ("null_check", {"pattern": "x"}, "pattern: niedozwolone pole"),
    ],
)
def test_invalid_parameters_are_rejected(client, database_id, check_type, parameters, message):
    response = create_rule(
        client, database_id, check_type=check_type, parameters=parameters, dimension="consistency"
    )

    assert response.status_code == 422
    assert message in response.text


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"check_type": None}, "wymaga podania typu kontroli"),
        ({"target_column": None}, "wymaga podania kolumny docelowej"),
        ({"custom_sql": "SELECT 1"}, "tylko dla reguł CUSTOM_SQL"),
        ({"total_sql": "SELECT 1"}, "tylko dla reguł CUSTOM_SQL"),
    ],
)
def test_invalid_built_in_rules_are_rejected(client, database_id, overrides, message):
    response = create_rule(client, database_id, **overrides)

    assert response.status_code == 422
    assert message in response.text


def custom_sql_payload(**overrides):
    payload = {
        "rule_type": "custom_sql",
        "check_type": None,
        "target_column": None,
        "custom_sql": "SELECT COUNT(*) FROM orders WHERE total < 0",
        "total_sql": "SELECT COUNT(*) FROM orders",
        "dimension": "consistency",
    }
    payload.update(overrides)
    return payload


def test_create_custom_sql_rule(client, database_id):
    response = create_rule(client, database_id, **custom_sql_payload())

    assert response.status_code == 200
    body = response.json()
    assert body["check_type"] is None
    assert body["total_sql"] == "SELECT COUNT(*) FROM orders"
    assert body["dimension"] == "consistency"


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"custom_sql": "  "}, "wymaga podania zapytania"),
        ({"check_type": "null_check"}, "nie może mieć typu kontroli"),
        ({"parameters": {"pattern": "x"}}, "nie przyjmuje parametrów"),
        ({"dimension": None}, "wymaga wybrania wymiaru jakości"),
    ],
)
def test_invalid_custom_sql_rules_are_rejected(client, database_id, overrides, message):
    response = create_rule(client, database_id, **custom_sql_payload(**overrides))

    assert response.status_code == 422
    assert message in response.text


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_anomaly_ratio": -0.1},
        {"max_anomaly_ratio": 1.1},
        {"weight": 0},
        {"interval_minutes": 0},
    ],
)
def test_numeric_ranges_are_enforced(client, database_id, overrides):
    assert create_rule(client, database_id, **overrides).status_code == 422


def test_schedule_and_threshold_fields_are_stored(client, database_id):
    response = create_rule(
        client,
        database_id,
        max_anomaly_ratio=0.05,
        weight=2.5,
        interval_minutes=60,
        is_active=False,
    )

    body = response.json()
    assert (body["max_anomaly_ratio"], body["weight"]) == (0.05, 2.5)
    assert (body["interval_minutes"], body["is_active"]) == (60, False)
    assert client.get("/rules/").json()[0]["id"] == body["id"]


def test_rule_history_exposes_new_fields(client, database_id, session_factory):
    rule_id = create_rule(client, database_id).json()["id"]
    with session_factory() as db:
        db.add(
            models.RuleExecutionHistory(
                rule_id=rule_id,
                status=models.ExecutionStatus.FAILED,
                trigger=models.ExecutionTrigger.SCHEDULED,
                anomaly_count=5,
                rows_scanned=100,
                duration_ms=42,
                anomaly_ratio=0.05,
            )
        )
        db.commit()

    response = client.get(f"/rules/{rule_id}/history")

    assert response.status_code == 200
    [entry] = response.json()
    assert entry["status"] == "failed"
    assert entry["trigger"] == "scheduled"
    assert (entry["anomaly_count"], entry["rows_scanned"], entry["duration_ms"]) == (5, 100, 42)
    assert entry["anomaly_ratio"] == 0.05
    assert entry["zscore"] is None
    assert entry["is_outlier"] is False


def test_database_rejects_built_in_rule_without_check_type(database_id, session_factory):
    with session_factory() as db:
        db.add(
            models.ValidationRule(
                database_id=database_id,
                name="bez typu",
                rule_type=models.RuleType.BUILT_IN,
                dimension=models.QualityDimension.COMPLETENESS,
                target_table="customers",
                target_column="email",
            )
        )
        # pg8000 reports check violations (SQLSTATE 23514) as ProgrammingError, not IntegrityError.
        with pytest.raises(DatabaseError, match="ck_validation_rules_type_consistency"):
            db.commit()
