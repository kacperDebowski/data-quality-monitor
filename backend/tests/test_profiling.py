from datetime import datetime, timedelta

import pytest
from kombu.exceptions import OperationalError
from sqlalchemy import create_engine, select, text

import celery_worker
import models
from crypto import encrypt_connection_uri
from introspection import IdentifierError
from profiling import MAX_VALUE_LENGTH, profile_table

UNREACHABLE_URI = "postgresql://u:p@127.0.0.1:1/db"
UUID_VALUE = "2f1c9a7e-4b3d-4e8a-9c1f-5d6e7f8a9b0c"


def by_column(profiles):
    return {profile.target_column: profile for profile in profiles}


# --- Profiling queries ---


def test_profiles_every_column_in_source_order(source_database_url):
    profiles = profile_table(source_database_url, "dq_source.customers")

    assert [p.target_column for p in profiles] == ["id", "email", "age", "country_code"]
    assert {p.target_table for p in profiles} == {"dq_source.customers"}
    assert {p.row_count for p in profiles} == {6}
    assert all(p.duration_ms >= 0 for p in profiles)


def test_counts_nulls_distinct_values_and_bounds(source_database_url):
    columns = by_column(profile_table(source_database_url, "dq_source.customers"))

    email, age, country = columns["email"], columns["age"], columns["country_code"]
    assert (email.null_count, email.distinct_count, email.min_value) == (1, 3, "a@x.pl")
    assert (age.null_count, age.distinct_count) == (1, 5)
    # Numeric bounds are compared as numbers, not as text ("200" > "-1" and > "40").
    assert (age.min_value, age.max_value) == ("-1", "200")
    assert (country.null_count, country.distinct_count) == (1, 3)
    assert (columns["id"].min_value, columns["id"].max_value) == ("1", "6")


def test_distribution_lists_most_frequent_values_without_nulls(source_database_url):
    columns = by_column(profile_table(source_database_url, "dq_source.customers"))

    email = columns["email"].value_distribution
    assert email[0] == {"value": "a@x.pl", "count": 3}
    assert {item["value"] for item in email[1:]} == {"b@x.pl", "brak-malpy"}
    assert columns["country_code"].value_distribution[0] == {"value": "PL", "count": 3}
    assert all(item["value"] is not None for item in email)


def test_single_column_is_profiled_alone(source_database_url):
    [profile] = profile_table(source_database_url, "dq_source.customers", "email")

    assert (profile.target_column, profile.row_count, profile.null_count) == ("email", 6, 1)


@pytest.fixture
def types_table(test_database_url, source_database_url):
    engine = create_engine(test_database_url)
    long_text = "x" * (MAX_VALUE_LENGTH + 50)
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE dq_source.profiling_types "
                "(flag boolean, doc json, note text, token uuid)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO dq_source.profiling_types VALUES "
                "(true, '{\"a\": 1}', :note, :uuid), (true, '{\"a\": 1}', 'krótki', :uuid), "
                "(false, '[]', NULL, NULL)"
            ),
            {"note": long_text, "uuid": UUID_VALUE},
        )
    yield "dq_source.profiling_types"
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE dq_source.profiling_types"))
    engine.dispose()


def test_types_without_ordering_or_equality_are_profiled(source_database_url, types_table):
    columns = by_column(profile_table(source_database_url, types_table))

    flag, doc = columns["flag"], columns["doc"]
    assert (flag.distinct_count, flag.min_value, flag.max_value) == (2, None, None)
    assert flag.value_distribution[0] == {"value": "true", "count": 2}
    # json has no equality operator; values are compared as text.
    assert (doc.distinct_count, doc.min_value) == (2, None)
    assert doc.value_distribution[0] == {"value": '{"a": 1}', "count": 2}


def test_uuid_column_is_profiled_without_bounds(source_database_url, types_table):
    # PostgreSQL 15 has no min(uuid) or max(uuid); the run must still succeed.
    token = by_column(profile_table(source_database_url, types_table))["token"]

    assert (token.row_count, token.null_count, token.distinct_count) == (3, 1, 1)
    assert (token.min_value, token.max_value) == (None, None)
    assert token.value_distribution == [{"value": UUID_VALUE, "count": 2}]


def test_long_values_are_shortened(source_database_url, types_table):
    note = by_column(profile_table(source_database_url, types_table))["note"]

    assert len(note.max_value) == MAX_VALUE_LENGTH
    assert note.max_value.endswith("…")
    assert all(len(item["value"]) <= MAX_VALUE_LENGTH for item in note.value_distribution)


@pytest.mark.parametrize(
    ("table", "column", "message"),
    [
        ("dq_source.missing", None, "Tabela dq_source.missing nie istnieje"),
        ("customers", None, "Tabela public.customers nie istnieje"),
        ("dq_source.customers", "missing", "Kolumna missing nie istnieje"),
        ("dq_source.customers", 'email" IS NULL --', "nie istnieje"),
    ],
)
def test_unknown_identifiers_are_rejected(source_database_url, table, column, message):
    with pytest.raises(IdentifierError, match=message):
        profile_table(source_database_url, table, column)


# --- Celery task ---


@pytest.fixture
def add_connection(session_factory, monkeypatch):
    monkeypatch.setattr(celery_worker, "SessionLocal", session_factory)

    def add(uri: str) -> int:
        with session_factory() as db:
            connection = models.DatabaseConnection(
                name="źródło", connection_uri_encrypted=encrypt_connection_uri(uri)
            )
            db.add(connection)
            db.commit()
            return connection.id

    return add


def stored_results(session_factory):
    with session_factory() as db:
        return db.query(models.ProfilingResult).order_by(models.ProfilingResult.id).all()


def test_task_stores_one_result_per_column(add_connection, session_factory, source_database_url):
    database_id = add_connection(source_database_url)

    result = celery_worker.profile_source_table.run(database_id, "dq_source.customers")

    assert result == {
        "status": "success",
        "target_table": "dq_source.customers",
        "columns": ["id", "email", "age", "country_code"],
    }
    rows = stored_results(session_factory)
    assert [row.target_column for row in rows] == ["id", "email", "age", "country_code"]
    assert len({row.profiled_at for row in rows}) == 1
    assert rows[1].value_distribution[0] == {"value": "a@x.pl", "count": 3}


def test_failed_task_stores_nothing(add_connection, session_factory):
    database_id = add_connection(UNREACHABLE_URI)

    result = celery_worker.profile_source_table.run(database_id, "dq_source.customers")

    assert result["status"] == "error"
    assert result["message"].startswith("Błąd połączenia z bazą źródłową")
    assert "Can't create a connection" not in result["message"]
    assert stored_results(session_factory) == []


def test_task_for_unknown_connection(add_connection):
    result = celery_worker.profile_source_table.run(999, "dq_source.customers")

    assert result == {"status": "error", "message": "Połączenie o ID 999 nie istnieje."}


# --- API ---


@pytest.fixture
def queued(monkeypatch):
    calls = []

    class FakeTask:
        id = "task-1"

    def apply_async(args, **options):
        calls.append(args)
        return FakeTask()

    monkeypatch.setattr(celery_worker.profile_source_table, "apply_async", apply_async)
    return calls


@pytest.fixture
def database_id(client, source_database_url):
    response = client.post(
        "/connections/", json={"name": "źródło", "connection_uri": source_database_url}
    )
    return response.json()["id"]


def test_request_queues_profiling_of_verified_table(client, database_id, queued):
    response = client.post(
        f"/connections/{database_id}/profiling", json={"table": "dq_source.customers"}
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": "queued",
        "task_id": "task-1",
        "target_table": "dq_source.customers",
        "target_column": None,
    }
    assert queued == [(database_id, "dq_source.customers", None)]


def test_request_for_single_column(client, database_id, queued):
    response = client.post(
        f"/connections/{database_id}/profiling",
        json={"table": "dq_source.customers", "column": "email"},
    )

    assert response.json()["target_column"] == "email"
    assert queued == [(database_id, "dq_source.customers", "email")]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"table": "customers"}, "Tabela public.customers nie istnieje"),
        ({"table": "dq_source.customers", "column": "missing"}, "Kolumna missing nie istnieje"),
    ],
)
def test_request_rejects_unknown_identifiers(client, database_id, queued, payload, message):
    response = client.post(f"/connections/{database_id}/profiling", json=payload)

    assert response.status_code == 422
    assert message in response.json()["detail"]
    assert queued == []


def test_request_for_unreachable_source_returns_bad_gateway(client, queued):
    database_id = client.post(
        "/connections/", json={"name": "nieosiągalna", "connection_uri": UNREACHABLE_URI}
    ).json()["id"]

    response = client.post(f"/connections/{database_id}/profiling", json={"table": "t"})

    assert response.status_code == 502
    assert queued == []


def test_request_is_published_fail_fast(client, database_id, monkeypatch):
    published = []

    class FakeTask:
        id = "task-1"

    def apply_async(args, **options):
        published.append(options)
        return FakeTask()

    monkeypatch.setattr(celery_worker.profile_source_table, "apply_async", apply_async)
    client.post(f"/connections/{database_id}/profiling", json={"table": "dq_source.customers"})

    assert published == [celery_worker.FAST_PUBLISH_OPTIONS]


def test_request_reports_unavailable_queue(client, database_id, session_factory, monkeypatch):
    """Defect D1 of docs/TESTS.md: a broker failure is a 503 with a Polish message, not a 500."""

    def broker_down(args, **options):
        raise OperationalError("Error 10061 connecting to 127.0.0.1:1.")

    monkeypatch.setattr(celery_worker.profile_source_table, "apply_async", broker_down)

    response = client.post(
        f"/connections/{database_id}/profiling", json={"table": "dq_source.customers"}
    )

    assert response.status_code == 503
    assert response.json()["detail"] == celery_worker.QUEUE_UNAVAILABLE_MESSAGE
    with session_factory() as db:
        assert db.scalars(select(models.ProfilingResult)).all() == []


@pytest.mark.parametrize("method", ["get", "post"])
def test_unknown_connection_returns_404(client, method):
    response = client.request(method, "/connections/999/profiling", json={"table": "t"})

    assert response.status_code == 404


def add_result(session_factory, database_id, table, column, profiled_at, row_count):
    with session_factory() as db:
        db.add(
            models.ProfilingResult(
                database_id=database_id,
                target_table=table,
                target_column=column,
                profiled_at=profiled_at,
                row_count=row_count,
                null_count=0,
                distinct_count=1,
                value_distribution=[{"value": "x", "count": row_count}],
                duration_ms=1,
            )
        )
        db.commit()


@pytest.fixture
def stored(session_factory, database_id):
    older, newer = datetime(2026, 1, 1), datetime(2026, 1, 2)
    for column in ("id", "email"):
        add_result(session_factory, database_id, "dq_source.customers", column, older, 5)
    add_result(session_factory, database_id, "dq_source.customers", "email", newer, 6)
    add_result(session_factory, database_id, "public.orders", "total", older, 9)
    return database_id


def results(client, database_id, **params):
    response = client.get(f"/connections/{database_id}/profiling", params=params)
    assert response.status_code == 200
    return [(r["target_table"], r["target_column"], r["row_count"]) for r in response.json()]


def test_latest_result_per_column_in_source_order(client, stored):
    assert results(client, stored) == [
        ("dq_source.customers", "id", 5),
        ("dq_source.customers", "email", 6),
        ("public.orders", "total", 9),
    ]


def test_results_filtered_by_table_and_column(client, stored):
    assert results(client, stored, table="orders") == [("public.orders", "total", 9)]
    assert results(client, stored, table="dq_source.customers", column="email") == [
        ("dq_source.customers", "email", 6)
    ]


def test_results_expose_statistics(client, stored):
    [entry] = client.get(f"/connections/{stored}/profiling", params={"column": "total"}).json()

    assert entry["value_distribution"] == [{"value": "x", "count": 9}]
    assert (entry["min_value"], entry["max_value"]) == (None, None)
    assert datetime.fromisoformat(entry["profiled_at"]) - datetime(2026, 1, 1) == timedelta(0)
