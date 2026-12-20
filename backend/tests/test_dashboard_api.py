from datetime import datetime, timedelta

import pytest

import models
from crypto import encrypt_connection_uri
from quality import compute_dqs, record_snapshot, scored_rules

BASE_TIME = datetime(2026, 1, 1, 12, 0)
Status = models.ExecutionStatus


def add_rule(db, connection, name, check_type, dimension, table, column, weight=1.0, active=True):
    rule = models.ValidationRule(
        database=connection,
        name=name,
        rule_type=models.RuleType.CUSTOM_SQL if check_type is None else models.RuleType.BUILT_IN,
        check_type=check_type,
        custom_sql="SELECT 0" if check_type is None else None,
        dimension=dimension,
        target_table=table,
        target_column=column,
        weight=weight,
        is_active=active,
    )
    db.add(rule)
    return rule


def add_execution(db, rule, minutes, status, anomalies=None, rows=None):
    db.add(
        models.RuleExecutionHistory(
            rule=rule,
            execution_time=BASE_TIME + timedelta(minutes=minutes),
            status=status,
            anomaly_count=anomalies,
            rows_scanned=rows,
            anomaly_ratio=None if rows is None else anomalies / rows,
            error_message="błąd" if status == Status.ERROR else None,
        )
    )


@pytest.fixture
def scenario(session_factory):
    """Expected DQS: (1 * 1.0 + 3 * 0.8 + 1 * 0.9) / 5 = 0.86.

    - nulls: latest run is ERROR, so the earlier SUCCESS (score 1.0) counts (ADR-022),
    - duplicates: weight 3, FAILED with 2 of 10 anomalies (score 0.8),
    - custom: CUSTOM_SQL, 1 of 10 anomalies (score 0.9),
    - regex: inactive, ignored despite score 0.0,
    - range: active, never run, unscored.
    """
    with session_factory() as db:
        connection = models.DatabaseConnection(
            name="źródło", connection_uri_encrypted=encrypt_connection_uri("postgresql://x/y")
        )
        dim = models.QualityDimension
        check = models.CheckType
        nulls = add_rule(db, connection, "nulls", check.NULL_CHECK, dim.COMPLETENESS, "s.t1", "a")
        dups = add_rule(
            db, connection, "dups", check.DUPLICATE, dim.UNIQUENESS, "s.t1", "b", weight=3
        )
        custom = add_rule(db, connection, "custom", None, dim.CONSISTENCY, "s.t2", None)
        regex = add_rule(
            db, connection, "regex", check.REGEX, dim.FORMAT, "s.t2", "c", active=False
        )
        add_rule(db, connection, "range", check.RANGE, dim.CONSISTENCY, "s.t1", "d")

        add_execution(db, nulls, 0, Status.FAILED, 5, 10)
        add_execution(db, nulls, 10, Status.SUCCESS, 0, 10)
        add_execution(db, nulls, 20, Status.ERROR)
        add_execution(db, dups, 15, Status.FAILED, 2, 10)
        add_execution(db, custom, 5, Status.SUCCESS, 1, 10)
        add_execution(db, regex, 30, Status.FAILED, 10, 10)
        db.commit()
        return connection.id


def test_dqs_is_weighted_mean_of_latest_results(session_factory, scenario):
    with session_factory() as db:
        result = compute_dqs(scored_rules(db, scenario))

    assert result.dqs == pytest.approx(0.86)
    assert result.dimension_scores == pytest.approx(
        {
            models.QualityDimension.COMPLETENESS: 1.0,
            models.QualityDimension.UNIQUENESS: 0.8,
            models.QualityDimension.CONSISTENCY: 0.9,
        }
    )


def test_dashboard(client, scenario):
    response = client.get(f"/connections/{scenario}/dashboard")

    assert response.status_code == 200
    body = response.json()
    assert body["dqs"] == pytest.approx(0.86)
    assert body["dimension_scores"] == pytest.approx(
        {"completeness": 1.0, "uniqueness": 0.8, "consistency": 0.9}
    )
    assert (body["rules_total"], body["rules_scored"]) == (4, 3)
    assert body["status_counts"] == {"success": 1, "failed": 1, "error": 1, "never_run": 1}
    assert body["anomalies_by_category"] == {
        "null_check": 0,
        "duplicate": 2,
        "custom_sql": 1,
        "range": 0,
    }
    assert body["last_execution_time"] == "2026-01-01T12:30:00"


def test_dashboard_without_results(client, session_factory):
    with session_factory() as db:
        connection = models.DatabaseConnection(
            name="pusta", connection_uri_encrypted=encrypt_connection_uri("postgresql://x/y")
        )
        db.add(connection)
        db.commit()
        connection_id = connection.id

    body = client.get(f"/connections/{connection_id}/dashboard").json()

    assert body["dqs"] is None
    assert body["dimension_scores"] == {}
    assert body["status_counts"]["never_run"] == 0


def test_quality_per_table(client, scenario):
    response = client.get(f"/connections/{scenario}/quality")

    assert response.status_code == 200
    rows = {row["target_table"]: row for row in response.json()}
    assert rows["s.t1"]["score"] == pytest.approx((1.0 + 3 * 0.8) / 4)
    assert (rows["s.t1"]["rules_total"], rows["s.t1"]["rules_scored"]) == (3, 2)
    assert (rows["s.t1"]["failed_rules"], rows["s.t1"]["anomaly_count"]) == (1, 2)
    assert rows["s.t2"]["score"] == pytest.approx(0.9)
    assert all(row["target_column"] is None for row in rows.values())


def test_quality_per_column(client, scenario):
    response = client.get(f"/connections/{scenario}/quality", params={"level": "column"})

    scores = {(r["target_table"], r["target_column"]): r["score"] for r in response.json()}
    assert scores == pytest.approx(
        {("s.t1", "a"): 1.0, ("s.t1", "b"): 0.8, ("s.t1", "d"): None, ("s.t2", None): 0.9}
    )


def test_quality_rejects_unknown_level(client, scenario):
    response = client.get(f"/connections/{scenario}/quality", params={"level": "schema"})

    assert response.status_code == 422


def test_record_snapshot_and_trend(client, session_factory, scenario):
    with session_factory() as db:
        snapshot = record_snapshot(db, scenario)
        assert snapshot.dqs == pytest.approx(0.86)
        snapshot.computed_at = BASE_TIME
        db.add(
            models.DqsSnapshot(
                database_id=scenario,
                computed_at=BASE_TIME + timedelta(days=1),
                dqs=0.5,
                dimension_scores={"completeness": 0.5},
            )
        )
        db.commit()

    full = client.get(f"/connections/{scenario}/dqs/trend").json()
    later = client.get(
        f"/connections/{scenario}/dqs/trend", params={"from": "2026-01-01T13:00:00Z"}
    ).json()

    assert [point["dqs"] for point in full] == pytest.approx([0.86, 0.5])
    assert full[0]["dimension_scores"]["uniqueness"] == pytest.approx(0.8)
    assert [point["dqs"] for point in later] == [0.5]


def test_no_snapshot_without_results(session_factory):
    with session_factory() as db:
        connection = models.DatabaseConnection(
            name="pusta", connection_uri_encrypted=encrypt_connection_uri("postgresql://x/y")
        )
        db.add(connection)
        db.commit()

        assert record_snapshot(db, connection.id) is None


def test_executions_log_with_filters_and_pagination(client, scenario):
    url = f"/connections/{scenario}/executions"

    everything = client.get(url).json()
    failed = client.get(url, params={"status": "failed"}).json()
    page = client.get(url, params={"limit": 2, "offset": 1}).json()

    assert everything["total"] == 6
    assert [item["execution_time"][11:16] for item in everything["items"]] == [
        "12:30",
        "12:20",
        "12:15",
        "12:10",
        "12:05",
        "12:00",
    ]
    assert everything["items"][0]["rule_name"] == "regex"
    assert everything["items"][1]["error_message"] == "błąd"
    assert failed["total"] == 3
    assert {item["status"] for item in failed["items"]} == {"failed"}
    assert page["total"] == 6
    assert [item["rule_name"] for item in page["items"]] == ["nulls", "dups"]


def test_rule_history_supports_offset_and_time_range(client, session_factory, scenario):
    with session_factory() as db:
        rule_id = db.query(models.ValidationRule).filter_by(name="nulls").one().id

    window = client.get(
        f"/rules/{rule_id}/history",
        params={"from": "2026-01-01T12:05:00", "to": "2026-01-01T12:25:00"},
    ).json()
    second = client.get(f"/rules/{rule_id}/history", params={"limit": 1, "offset": 1}).json()

    assert [entry["status"] for entry in window] == ["error", "success"]
    assert [entry["status"] for entry in second] == ["success"]


@pytest.mark.parametrize("path", ["dashboard", "dqs/trend", "quality", "executions"])
def test_unknown_connection_returns_404(client, path):
    assert client.get(f"/connections/999/{path}").status_code == 404


# --- Aggregated DQS trend: the bucket parameter (ADR-041) ---

DAY = datetime(2026, 3, 10)


@pytest.fixture
def trend_sources(session_factory):
    """Two sources; the second only checks that its snapshots never leak into the first."""
    with session_factory() as db:
        connections = [
            models.DatabaseConnection(
                name=name, connection_uri_encrypted=encrypt_connection_uri("postgresql://x/y")
            )
            for name in ("trend", "inne")
        ]
        db.add_all(connections)
        db.commit()
        return connections[0].id, connections[1].id


def add_snapshots(session_factory, database_id, points):
    """points: (time offset from DAY, dqs); dimension_scores mirror dqs to identify the snapshot."""
    with session_factory() as db:
        for offset, dqs in points:
            db.add(
                models.DqsSnapshot(
                    database_id=database_id,
                    computed_at=DAY + offset,
                    dqs=dqs,
                    dimension_scores={"completeness": dqs},
                )
            )
        db.commit()


def trend(client, database_id, **params):
    response = client.get(f"/connections/{database_id}/dqs/trend", params=params)
    assert response.status_code == 200
    return response.json()


def summary(points):
    return [(point["computed_at"], point["dqs"], point["dqs_min"]) for point in points]


def test_daily_trend_keeps_last_snapshot_and_minimum(client, session_factory, trend_sources):
    source, other = trend_sources
    add_snapshots(
        session_factory,
        source,
        [
            (timedelta(hours=10), 0.9),
            (timedelta(hours=15), 0.7),
            (timedelta(hours=23, minutes=30), 0.8),
            (timedelta(days=1, hours=1), 0.95),
        ],
    )
    add_snapshots(session_factory, other, [(timedelta(hours=12), 0.1)])

    points = trend(client, source, bucket="day")

    assert summary(points) == [
        ("2026-03-10T23:30:00", 0.8, 0.7),
        ("2026-03-11T01:00:00", 0.95, 0.95),
    ]
    assert points[0]["dimension_scores"] == {"completeness": 0.8}


def test_hourly_trend_groups_by_hour(client, session_factory, trend_sources):
    source, _ = trend_sources
    add_snapshots(
        session_factory,
        source,
        [
            (timedelta(hours=10, minutes=5), 0.6),
            (timedelta(hours=10, minutes=40), 0.9),
            (timedelta(hours=11, minutes=10), 0.85),
        ],
    )

    assert summary(trend(client, source, bucket="hour")) == [
        ("2026-03-10T10:40:00", 0.9, 0.6),
        ("2026-03-10T11:10:00", 0.85, 0.85),
    ]


def test_equal_times_in_a_bucket_are_resolved_by_id(client, session_factory, trend_sources):
    source, _ = trend_sources
    add_snapshots(session_factory, source, [(timedelta(hours=8), 0.5)])
    add_snapshots(session_factory, source, [(timedelta(hours=8), 0.75)])

    assert summary(trend(client, source, bucket="day")) == [("2026-03-10T08:00:00", 0.75, 0.5)]


def test_trend_without_bucket_is_unchanged(client, session_factory, trend_sources):
    source, _ = trend_sources
    add_snapshots(session_factory, source, [(timedelta(hours=10), 0.9), (timedelta(hours=15), 0.7)])

    assert summary(trend(client, source)) == [
        ("2026-03-10T10:00:00", 0.9, None),
        ("2026-03-10T15:00:00", 0.7, None),
    ]


def test_time_range_is_applied_before_grouping(client, session_factory, trend_sources):
    source, _ = trend_sources
    add_snapshots(
        session_factory,
        source,
        [
            (timedelta(hours=6), 0.2),
            (timedelta(hours=12), 0.9),
            (timedelta(hours=18), 0.8),
            (timedelta(hours=22), 0.3),
        ],
    )

    points = trend(
        client,
        source,
        bucket="day",
        **{"from": "2026-03-10T09:00:00Z", "to": "2026-03-10T20:00:00Z"},
    )

    assert summary(points) == [("2026-03-10T18:00:00", 0.8, 0.8)]


def test_unknown_bucket_is_rejected(client, trend_sources):
    source, _ = trend_sources

    response = client.get(f"/connections/{source}/dqs/trend", params={"bucket": "week"})

    assert response.status_code == 422
