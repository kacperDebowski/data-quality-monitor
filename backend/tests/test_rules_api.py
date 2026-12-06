from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import DatabaseError

import models


@pytest.fixture
def database_id(client, source_database_url):
    response = client.post(
        "/connections/", json={"name": "źródło", "connection_uri": source_database_url}
    )
    return response.json()["id"]


def rule_payload(database_id, **overrides):
    payload = {
        "database_id": database_id,
        "name": "Brakujące e-maile",
        "target_table": "dq_source.customers",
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
    ("check_type", "column", "parameters", "default", "override"),
    [
        ("range", "age", {"min": 0, "max": 150}, "format", "consistency"),
        (
            "foreign_key",
            "country_code",
            {"ref_table": "dq_source.countries", "ref_column": "code"},
            "consistency",
            "format",
        ),
    ],
)
def test_range_and_foreign_key_have_overridable_default_dimension(
    client, database_id, check_type, column, parameters, default, override
):
    common = {"check_type": check_type, "target_column": column, "parameters": parameters}
    without_dimension = create_rule(client, database_id, **common)
    with_dimension = create_rule(client, database_id, **common, dimension=override)

    assert without_dimension.status_code == 200
    assert without_dimension.json()["dimension"] == default
    assert with_dimension.json()["dimension"] == override


def test_range_parameters_keep_open_bound(client, database_id):
    response = create_rule(
        client,
        database_id,
        check_type="range",
        target_column="age",
        parameters={"min": 18},
        dimension="consistency",
    )

    assert response.json()["parameters"] == {"min": 18, "max": None}


@pytest.mark.parametrize(
    ("check_type", "parameters", "message"),
    [
        ("regex", {}, "pattern: pole wymagane"),
        ("regex", {"pattern": "x", "flags": "i"}, "flags: niedozwolone pole"),
        ("range", {}, "co najmniej jednej granicy"),
        ("range", {"min": 10, "max": 1}, "nie może być większa"),
        ("foreign_key", {"ref_table": "dq_source.countries"}, "ref_column: pole wymagane"),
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


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"target_table": "dq_source.missing"}, "Tabela dq_source.missing nie istnieje"),
        ({"target_table": "missing"}, "Tabela public.missing nie istnieje"),
        ({"target_column": "missing"}, "Kolumna missing nie istnieje w tabeli dq_source.customers"),
        (
            {"check_type": "range", "parameters": {"min": 0}, "dimension": "consistency"},
            "wymaga kolumny liczbowej, a kolumna email ma typ text",
        ),
        (
            {
                "check_type": "foreign_key",
                "dimension": "consistency",
                "parameters": {"ref_table": "dq_source.countries", "ref_column": "missing"},
            },
            "Kolumna missing nie istnieje w tabeli dq_source.countries",
        ),
        (
            {
                "check_type": "foreign_key",
                "dimension": "consistency",
                "parameters": {"ref_table": "dq_source.missing", "ref_column": "code"},
            },
            "Tabela dq_source.missing nie istnieje",
        ),
    ],
)
def test_identifiers_must_exist_in_source(client, database_id, overrides, message):
    response = create_rule(client, database_id, **overrides)

    assert response.status_code == 422
    assert message in response.json()["detail"]


def test_identifier_injection_is_rejected(client, database_id):
    response = create_rule(client, database_id, target_column='email" IS NULL OR 1=1 --')

    assert response.status_code == 422
    assert "nie istnieje" in response.json()["detail"]


def test_custom_sql_target_table_must_exist(client, database_id):
    response = create_rule(
        client, database_id, **custom_sql_payload(), target_table="dq_source.missing"
    )

    assert response.status_code == 422


def test_unreachable_source_returns_bad_gateway(client):
    database_id = client.post(
        "/connections/",
        json={"name": "nieosiągalna", "connection_uri": "postgresql://u:p@127.0.0.1:1/db"},
    ).json()["id"]

    response = create_rule(client, database_id)

    assert response.status_code == 502
    assert response.json()["detail"].startswith("Błąd połączenia z bazą źródłową")


def test_scheduled_rule_is_due_at_the_next_dispatcher_tick(client, database_id):
    before = datetime.now(UTC).replace(tzinfo=None)

    body = create_rule(client, database_id, interval_minutes=15).json()

    assert before <= datetime.fromisoformat(body["next_run_at"]) <= before + timedelta(minutes=1)


def test_update_rule_settings(client, database_id):
    rule_id = create_rule(client, database_id).json()["id"]

    response = client.patch(
        f"/rules/{rule_id}",
        json={
            "name": "Nowa nazwa",
            "description": "opis",
            "dimension": "consistency",
            "max_anomaly_ratio": 0.2,
            "weight": 3,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["name"], body["description"], body["dimension"]) == (
        "Nowa nazwa",
        "opis",
        "consistency",
    )
    assert (body["max_anomaly_ratio"], body["weight"]) == (0.2, 3)
    assert (body["target_column"], body["check_type"]) == ("email", "null_check")
    assert client.get("/rules/").json()[0]["name"] == "Nowa nazwa"


def test_update_keeps_omitted_fields_and_allows_clearing_description(client, database_id):
    rule_id = create_rule(client, database_id, description="opis", weight=2).json()["id"]

    body = client.patch(f"/rules/{rule_id}", json={"description": None}).json()

    assert body["description"] is None
    assert body["weight"] == 2


def test_enabling_schedule_sets_next_run(client, database_id):
    rule_id = create_rule(client, database_id).json()["id"]

    body = client.patch(f"/rules/{rule_id}", json={"interval_minutes": 30}).json()

    assert body["interval_minutes"] == 30
    assert body["next_run_at"] is not None


@pytest.mark.parametrize(
    "changes",
    [{"interval_minutes": None}, {"is_active": False}],
    ids=["manual-only", "deactivated"],
)
def test_disabling_schedule_clears_next_run(client, database_id, changes):
    rule_id = create_rule(client, database_id, interval_minutes=30).json()["id"]

    body = client.patch(f"/rules/{rule_id}", json=changes).json()

    assert body["next_run_at"] is None


def test_unrelated_change_keeps_next_run(client, database_id, session_factory):
    rule_id = create_rule(client, database_id, interval_minutes=30).json()["id"]
    planned = datetime(2030, 1, 1)
    with session_factory() as db:
        db.get(models.ValidationRule, rule_id).next_run_at = planned
        db.commit()

    body = client.patch(f"/rules/{rule_id}", json={"weight": 2, "is_active": True}).json()

    assert datetime.fromisoformat(body["next_run_at"]) == planned


@pytest.mark.parametrize(
    "field",
    ["database_id", "target_table", "target_column", "check_type", "parameters", "custom_sql"],
)
def test_fields_defining_the_check_cannot_be_changed(client, database_id, field):
    rule_id = create_rule(client, database_id).json()["id"]

    response = client.patch(f"/rules/{rule_id}", json={field: None})

    assert response.status_code == 422
    assert f"Nie można zmienić pól: {field}" in response.text


@pytest.mark.parametrize(
    "changes",
    [
        {"name": None},
        {"name": ""},
        {"weight": None},
        {"weight": 0},
        {"max_anomaly_ratio": 1.5},
        {"interval_minutes": 0},
        {"is_active": None},
        {"dimension": None},
        {"next_run_at": "2030-01-01T00:00:00"},
    ],
)
def test_invalid_updates_are_rejected(client, database_id, changes):
    rule_id = create_rule(client, database_id).json()["id"]

    assert client.patch(f"/rules/{rule_id}", json=changes).status_code == 422


def test_update_of_unknown_rule_returns_404(client):
    response = client.patch("/rules/999", json={"weight": 2})

    assert response.status_code == 404
    assert response.json()["detail"] == "Nie znaleziono takiej reguły"


def test_read_rule(client, database_id):
    rule_id = create_rule(client, database_id).json()["id"]

    response = client.get(f"/rules/{rule_id}")

    assert response.status_code == 200
    assert response.json()["id"] == rule_id
    assert response.json()["target_table"] == "dq_source.customers"


def test_read_unknown_rule_returns_404(client):
    response = client.get("/rules/999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Nie znaleziono takiej reguły"


@pytest.fixture
def filtered_rules(client, database_id, source_database_url):
    other_database_id = client.post(
        "/connections/", json={"name": "drugie", "connection_uri": source_database_url}
    ).json()["id"]
    created = {
        "email": create_rule(client, database_id),
        "inactive": create_rule(client, database_id, check_type="duplicate", is_active=False),
        "countries": create_rule(
            client, database_id, target_table="dq_source.countries", target_column="code"
        ),
        "other_db": create_rule(client, other_database_id),
    }
    ids = {name: response.json()["id"] for name, response in created.items()}
    return database_id, other_database_id, ids


def rule_ids(client, **params):
    response = client.get("/rules/", params=params)
    assert response.status_code == 200
    return [rule["id"] for rule in response.json()]


def test_rules_are_listed_in_creation_order_without_filters(client, filtered_rules):
    _, _, ids = filtered_rules

    assert rule_ids(client) == list(ids.values())


def test_rules_filtered_by_database(client, filtered_rules):
    database_id, other_database_id, ids = filtered_rules

    assert rule_ids(client, database_id=other_database_id) == [ids["other_db"]]
    assert ids["other_db"] not in rule_ids(client, database_id=database_id)


def test_rules_filtered_by_table(client, filtered_rules):
    _, _, ids = filtered_rules

    assert rule_ids(client, table="dq_source.countries") == [ids["countries"]]
    assert rule_ids(client, table="countries") == []


def test_unqualified_table_filter_means_public_schema(client, database_id, session_factory):
    rule_id = create_rule(client, database_id).json()["id"]
    with session_factory() as db:
        db.get(models.ValidationRule, rule_id).target_table = "public.customers"
        db.commit()

    assert rule_ids(client, table="customers") == [rule_id]


def test_rules_filtered_by_dimension_and_activity(client, filtered_rules):
    database_id, _, ids = filtered_rules

    assert rule_ids(client, dimension="uniqueness") == [ids["inactive"]]
    assert rule_ids(client, is_active=False) == [ids["inactive"]]
    assert ids["inactive"] not in rule_ids(client, is_active=True)
    assert rule_ids(client, database_id=database_id, dimension="completeness", is_active=True) == [
        ids["email"],
        ids["countries"],
    ]


def test_invalid_dimension_filter_is_rejected(client):
    assert client.get("/rules/", params={"dimension": "unknown"}).status_code == 422
