import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from config import Settings
from crypto import (
    ConnectionUriDecryptionError,
    decrypt_connection_uri,
    encrypt_connection_uri,
    mask_connection_uri,
)

URI = "postgresql+pg8000://reader:s3cret@127.0.0.1:5433/source_db"


def test_encryption_round_trip_hides_plaintext():
    token = encrypt_connection_uri(URI)

    assert "s3cret" not in token
    assert decrypt_connection_uri(token) == URI


def test_decryption_with_other_key_fails():
    foreign_token = Fernet(Fernet.generate_key()).encrypt(URI.encode()).decode()

    with pytest.raises(ConnectionUriDecryptionError, match="FERNET_KEY"):
        decrypt_connection_uri(foreign_token)


def test_decryption_of_garbage_fails():
    with pytest.raises(ConnectionUriDecryptionError):
        decrypt_connection_uri("not-a-token")


@pytest.mark.parametrize(
    ("uri", "expected"),
    [
        (URI, "postgresql+pg8000://reader:***@127.0.0.1:5433/source_db"),
        (
            "postgresql://reader:p%40ss%3Aw0rd@db.example.com/source",
            "postgresql://reader:***@db.example.com/source",
        ),
        ("postgresql://reader@127.0.0.1/source", "postgresql://reader@127.0.0.1/source"),
    ],
)
def test_mask_connection_uri_hides_password(uri, expected):
    assert mask_connection_uri(uri) == expected


def test_mask_connection_uri_hides_password_in_query():
    masked = mask_connection_uri(
        "postgresql://reader@127.0.0.1/source?password=s3cret&sslmode=require"
    )

    assert masked == "postgresql://reader@127.0.0.1/source?password=***&sslmode=require"


def test_invalid_fernet_key_is_rejected(monkeypatch):
    monkeypatch.setenv("FERNET_KEY", "too-short")

    with pytest.raises(ValidationError, match="FERNET_KEY"):
        Settings(_env_file=None)


def test_missing_fernet_key_is_rejected(monkeypatch):
    monkeypatch.delenv("FERNET_KEY")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
