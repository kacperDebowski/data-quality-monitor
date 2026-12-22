from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.engine import make_url

from config import get_settings
from source_db import UserFacingError

MASK = "***"
# libpq accepts credentials as query parameters as well as in the userinfo part of the URI.
SENSITIVE_QUERY_KEYS = {"password", "sslpassword"}


class ConnectionUriDecryptionError(UserFacingError):
    pass


def _fernet() -> Fernet:
    return Fernet(get_settings().fernet_key)


def encrypt_text(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_text(token: str, what: str = "danych") -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeEncodeError):
        raise ConnectionUriDecryptionError(
            f"Nie można odszyfrować {what}. Sprawdź, czy FERNET_KEY jest tym samym "
            "kluczem, którym zaszyfrowano dane."
        ) from None


def encrypt_connection_uri(uri: str) -> str:
    return encrypt_text(uri)


def decrypt_connection_uri(token: str) -> str:
    return decrypt_text(token, "adresu połączenia")


def mask_connection_uri(uri: str) -> str:
    url = make_url(uri)
    masked_query = {key: MASK for key in url.query if key.lower() in SENSITIVE_QUERY_KEYS}
    if masked_query:
        url = url.update_query_dict(masked_query)
    # render_as_string percent-encodes query values, which would turn the mask into %2A%2A%2A.
    return url.render_as_string(hide_password=True).replace(quote(MASK, safe=""), MASK)
