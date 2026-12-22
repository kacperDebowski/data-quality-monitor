import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

READER_ROLE = "dq_test_reader"
READER_PASSWORD = "reader-test-password"


def create_connection(client, uri):
    return client.post("/connections/", json={"name": "źródło", "connection_uri": uri}).json()["id"]


def find_table(body, qualified_name):
    return next((t for t in body["tables"] if t["qualified_name"] == qualified_name), None)


def test_schema_lists_tables_and_columns_in_order(client, source_database_url):
    connection_id = create_connection(client, source_database_url)

    response = client.get(f"/connections/{connection_id}/schema")

    assert response.status_code == 200
    body = response.json()
    customers = find_table(body, "dq_source.customers")
    assert customers["schema_name"] == "dq_source"
    assert customers["table_type"] == "table"
    assert [(c["name"], c["data_type"]) for c in customers["columns"]] == [
        ("id", "integer"),
        ("email", "text"),
        ("age", "integer"),
        ("country_code", "text"),
    ]
    schemas = {t["schema_name"] for t in body["tables"]}
    assert not schemas & {"pg_catalog", "information_schema"}


def test_schema_of_unknown_connection_returns_404(client):
    assert client.get("/connections/999/schema").status_code == 404


def test_schema_of_unreachable_source_returns_bad_gateway(client):
    connection_id = create_connection(client, "postgresql://u:p@127.0.0.1:1/db")

    response = client.get(f"/connections/{connection_id}/schema")

    assert response.status_code == 502
    assert response.json()["detail"].startswith("Błąd połączenia z bazą źródłową: nie można")


@pytest.fixture
def reader_uri(source_database_url):
    """A role with SELECT on dq_source.customers only, as in docs/source_readonly_role.sql."""
    admin = create_engine(source_database_url)
    database = make_url(source_database_url).database
    with admin.begin() as connection:
        connection.execute(text(f"DROP ROLE IF EXISTS {READER_ROLE}"))
        connection.execute(text(f"CREATE ROLE {READER_ROLE} LOGIN PASSWORD '{READER_PASSWORD}'"))
        connection.execute(text(f"GRANT CONNECT ON DATABASE {database} TO {READER_ROLE}"))
        connection.execute(text(f"GRANT USAGE ON SCHEMA dq_source TO {READER_ROLE}"))
        connection.execute(text(f"GRANT SELECT ON dq_source.customers TO {READER_ROLE}"))
    url = make_url(source_database_url).set(username=READER_ROLE, password=READER_PASSWORD)
    yield url.render_as_string(hide_password=False)
    with admin.begin() as connection:
        connection.execute(text(f"DROP OWNED BY {READER_ROLE}"))
        connection.execute(text(f"DROP ROLE {READER_ROLE}"))
    admin.dispose()


def test_schema_and_rules_are_limited_to_readable_tables(client, reader_uri):
    connection_id = create_connection(client, reader_uri)

    tables = client.get(f"/connections/{connection_id}/schema").json()["tables"]
    rule = client.post(
        "/rules/",
        json={
            "database_id": connection_id,
            "name": "kraje",
            "target_table": "dq_source.countries",
            "target_column": "code",
            "check_type": "null_check",
        },
    )

    assert [t["qualified_name"] for t in tables] == ["dq_source.customers"]
    assert rule.status_code == 422
    assert "konto nie ma do niej dostępu" in rule.json()["detail"]
