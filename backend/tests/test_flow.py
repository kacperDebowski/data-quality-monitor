"""End-to-end flow of docs/TESTS.md (P1 to P9) through the API on a read-only source account.

The source account is set up as in docs/source_readonly_role.sql. Celery tasks run eagerly in
place of the broker, so every step goes through the same endpoints and tasks as in the app.
"""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

import celery_worker

READER_ROLE = "dq_flow_reader"
READER_PASSWORD = "flow-reader-password"
CUSTOMERS = "dq_source.customers"


@pytest.fixture
def reader_uri(source_database_url):
    admin = create_engine(source_database_url)
    database = make_url(source_database_url).database
    statements = [
        f"DROP ROLE IF EXISTS {READER_ROLE}",
        f"CREATE ROLE {READER_ROLE} LOGIN PASSWORD '{READER_PASSWORD}'",
        f"GRANT CONNECT ON DATABASE {database} TO {READER_ROLE}",
        f"GRANT USAGE ON SCHEMA dq_source TO {READER_ROLE}",
        f"GRANT SELECT ON ALL TABLES IN SCHEMA dq_source TO {READER_ROLE}",
        f"ALTER ROLE {READER_ROLE} SET default_transaction_read_only = on",
        f"ALTER ROLE {READER_ROLE} SET statement_timeout = '60s'",
    ]
    with admin.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    url = make_url(source_database_url).set(username=READER_ROLE, password=READER_PASSWORD)
    yield url.render_as_string(hide_password=False)
    with admin.begin() as connection:
        connection.execute(text(f"DROP OWNED BY {READER_ROLE}"))
        connection.execute(text(f"DROP ROLE {READER_ROLE}"))
    admin.dispose()


@pytest.fixture
def eager_tasks(monkeypatch, session_factory):
    """Runs queued tasks at once and records how each was queued."""
    monkeypatch.setattr(celery_worker, "SessionLocal", session_factory)
    queued = []

    class FakeTask:
        id = "task-1"

    for task in (celery_worker.execute_validation_rule, celery_worker.profile_source_table):

        def delay(*args, task=task):
            queued.append((task.name, args))
            task.run(*args)
            return FakeTask()

        def apply_async(args, delay=delay, **options):
            return delay(*args)

        monkeypatch.setattr(task, "delay", delay)
        monkeypatch.setattr(task, "apply_async", apply_async)
    return queued


def built_in(database_id, name, column, check_type, parameters=None, max_ratio=0.5, **extra):
    return {
        "database_id": database_id,
        "name": name,
        "target_table": CUSTOMERS,
        "target_column": column,
        "check_type": check_type,
        "parameters": parameters or {},
        "max_anomaly_ratio": max_ratio,
        **extra,
    }


def test_full_flow_on_read_only_source(client_as, reader_uri, eager_tasks):
    admin, steward, viewer = client_as("admin"), client_as("steward"), client_as("viewer")

    # P1: a source with the read-only account; the API returns the URI with a masked password.
    response = admin.post("/connections/", json={"name": "sklep", "connection_uri": reader_uri})
    assert response.status_code == 200
    database_id = response.json()["id"]
    assert READER_PASSWORD not in response.text

    # P2: connection test.
    check = steward.post(f"/connections/{database_id}/test").json()
    assert (check["ok"], check["message"]) == (True, "Połączenie z bazą źródłową działa.")

    # P3: profiling of one column.
    response = steward.post(
        f"/connections/{database_id}/profiling", json={"table": CUSTOMERS, "column": "email"}
    )
    assert response.status_code == 200
    [profile] = steward.get(
        f"/connections/{database_id}/profiling", params={"table": CUSTOMERS, "column": "email"}
    ).json()
    assert (profile["row_count"], profile["null_count"], profile["distinct_count"]) == (6, 1, 3)

    # P4: one rule of each built-in type and a custom_sql rule; anomalies out of 6 rows in
    # brackets. The null check has threshold 0 and fails; the custom_sql rule is scheduled.
    payloads = [
        built_in(database_id, "Braki e-maili", "email", "null_check", max_ratio=0),  # 1
        built_in(database_id, "Duplikaty e-maili", "email", "duplicate"),  # 2
        built_in(database_id, "Format e-maila", "email", "regex", {"pattern": "^[^@]+@[^@]+$"}),
        built_in(database_id, "Wiek", "age", "range", {"min": 0, "max": 150}),  # 2
        built_in(
            database_id,
            "Kraj",
            "country_code",
            "foreign_key",
            {"ref_table": "dq_source.countries", "ref_column": "code"},
        ),  # 1
        {
            "database_id": database_id,
            "name": "Ujemny wiek",
            "rule_type": "custom_sql",
            "target_table": CUSTOMERS,
            "custom_sql": f"SELECT COUNT(*) FROM {CUSTOMERS} WHERE age < 0",  # 1
            "dimension": "consistency",
            "max_anomaly_ratio": 0.5,
            "interval_minutes": 5,
        },
    ]
    rule_ids = []
    for payload in payloads:
        response = steward.post("/rules/", json=payload)
        assert response.status_code == 200, response.text
        rule_ids.append(response.json()["id"])
    scheduled_rule_id = rule_ids[-1]

    # P5: manual execution of the built-in rules.
    for rule_id in rule_ids[:-1]:
        assert steward.post(f"/rules/{rule_id}/execute").json()["status"] == "queued"

    # P6: the dispatcher of Celery Beat queues the scheduled rule as due.
    assert celery_worker.dispatch_scheduled_rules.run() == [scheduled_rule_id]
    assert eager_tasks[-1] == (
        "execute_validation_rule",
        (scheduled_rule_id, "scheduled"),
    )

    # P7: dashboard; the DQS is the mean of 1 - anomalies / 6 over the six rules (ADR-012).
    dashboard = viewer.get(f"/connections/{database_id}/dashboard").json()
    assert dashboard["dqs"] == pytest.approx((5 + 4 + 5 + 4 + 5 + 5) / 36)
    assert (dashboard["rules_total"], dashboard["rules_scored"]) == (6, 6)
    assert dashboard["status_counts"] == {"success": 5, "failed": 1, "error": 0, "never_run": 0}
    assert set(dashboard["dimension_scores"]) == {
        "completeness",
        "uniqueness",
        "format",
        "consistency",
    }

    # P8: execution history of the connection and of one rule.
    log = viewer.get(f"/connections/{database_id}/executions").json()
    assert log["total"] == 6
    triggers = {entry["rule_id"]: entry["trigger"] for entry in log["items"]}
    assert triggers[scheduled_rule_id] == "scheduled"
    assert [triggers[rule_id] for rule_id in rule_ids[:-1]] == ["manual"] * 5
    [entry] = viewer.get(f"/rules/{rule_ids[0]}/history").json()
    assert (entry["status"], entry["anomaly_count"], entry["rows_scanned"]) == ("failed", 1, 6)

    # P9: the failed rule raised a notification; the steward acknowledges it.
    [notification] = viewer.get("/notifications/", params={"database_id": database_id}).json()
    assert (notification["kind"], notification["rule_id"]) == ("rule_failed", rule_ids[0])
    assert viewer.post(f"/notifications/{notification['id']}/ack").status_code == 403
    acknowledged = steward.post(f"/notifications/{notification['id']}/ack").json()
    assert acknowledged["acknowledged_at"] is not None
    unread = viewer.get("/notifications/", params={"database_id": database_id, "unread": True})
    assert unread.json() == []
