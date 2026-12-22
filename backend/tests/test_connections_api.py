from cryptography.fernet import Fernet
from sqlalchemy.engine import make_url

import models
from crypto import decrypt_connection_uri

URI = "postgresql+pg8000://reader:s3cret@127.0.0.1:5433/source_db"
MASKED_URI = "postgresql+pg8000://reader:***@127.0.0.1:5433/source_db"


def create_connection(client, uri=URI):
    return client.post("/connections/", json={"name": "Źródło testowe", "connection_uri": uri})


def test_create_connection_stores_ciphertext_and_returns_masked_uri(client, session_factory):
    response = create_connection(client)

    assert response.status_code == 200
    body = response.json()
    assert body["connection_uri"] == MASKED_URI
    assert "s3cret" not in response.text

    with session_factory() as db:
        stored = db.get(models.DatabaseConnection, body["id"])
        assert "s3cret" not in stored.connection_uri_encrypted
        assert decrypt_connection_uri(stored.connection_uri_encrypted) == URI


def test_list_connections_returns_masked_uris(client):
    create_connection(client)

    response = client.get("/connections/")

    assert response.status_code == 200
    assert [c["connection_uri"] for c in response.json()] == [MASKED_URI]
    assert "s3cret" not in response.text


def test_list_order_by_id_survives_an_update(client):
    first_id = create_connection(client).json()["id"]
    second_id = create_connection(client).json()["id"]

    patched = client.patch(f"/connections/{first_id}", json={"name": "Zmieniona nazwa"})

    assert patched.status_code == 200
    assert [c["id"] for c in client.get("/connections/").json()] == [first_id, second_id]


def test_create_connection_rejects_malformed_uri(client):
    response = create_connection(client, uri="to nie jest uri")

    assert response.status_code == 422
    assert "Nieprawidłowy format" in response.text


def test_create_connection_rejects_non_postgresql_uri(client):
    response = create_connection(client, uri="mysql://reader:s3cret@127.0.0.1/source_db")

    assert response.status_code == 422
    assert "PostgreSQL" in response.text


def test_undecryptable_uri_returns_polish_error(client, session_factory):
    foreign_token = Fernet(Fernet.generate_key()).encrypt(URI.encode()).decode()
    with session_factory() as db:
        db.add(models.DatabaseConnection(name="obcy klucz", connection_uri_encrypted=foreign_token))
        db.commit()

    response = client.get("/connections/")

    assert response.status_code == 500
    assert "Nie można odszyfrować" in response.json()["detail"]


def test_delete_connection(client):
    connection_id = create_connection(client).json()["id"]

    assert client.delete(f"/connections/{connection_id}").status_code == 200
    assert client.get("/connections/").json() == []
    assert client.delete(f"/connections/{connection_id}").status_code == 404


def test_read_connection_returns_masked_uri(client):
    connection_id = create_connection(client).json()["id"]

    response = client.get(f"/connections/{connection_id}")

    assert response.status_code == 200
    assert response.json()["id"] == connection_id
    assert response.json()["connection_uri"] == MASKED_URI
    assert "s3cret" not in response.text


def test_read_unknown_connection_returns_404(client):
    response = client.get("/connections/999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Nie znaleziono takiego połączenia"


def test_connection_test_succeeds_for_reachable_source(client, source_database_url):
    connection_id = create_connection(client, uri=source_database_url).json()["id"]

    response = client.post(f"/connections/{connection_id}/test")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["connection_id"] == connection_id
    assert body["message"] == "Połączenie z bazą źródłową działa."
    assert body["server_version"].startswith("15")
    assert body["duration_ms"] >= 0


def test_connection_test_reports_unreachable_source(client):
    connection_id = create_connection(client, uri="postgresql://u:s3cret@127.0.0.1:1/db").json()[
        "id"
    ]

    response = client.post(f"/connections/{connection_id}/test")

    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["message"].startswith("Błąd połączenia z bazą źródłową: nie można")
    assert (body["server_version"], body["duration_ms"]) == (None, None)
    assert "s3cret" not in response.text


def test_connection_test_reports_rejected_credentials(client, source_database_url):
    wrong_password = make_url(source_database_url).set(password="zle-haslo")
    uri = wrong_password.render_as_string(hide_password=False)
    connection_id = create_connection(client, uri=uri).json()["id"]

    body = client.post(f"/connections/{connection_id}/test").json()

    assert body["ok"] is False
    assert body["message"].startswith("Błąd bazy źródłowej: nieprawidłowy użytkownik lub hasło")
    assert "zle-haslo" not in body["message"]
    assert "authentication failed" not in body["message"]


def test_connection_test_of_unknown_connection_returns_404(client):
    assert client.post("/connections/999/test").status_code == 404
