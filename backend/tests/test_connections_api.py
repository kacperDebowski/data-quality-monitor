from cryptography.fernet import Fernet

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
