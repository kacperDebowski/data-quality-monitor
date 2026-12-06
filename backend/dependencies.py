from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

import models
from crypto import decrypt_connection_uri
from database import get_db
from security import InvalidTokenError, decode_access_token
from source_db import SourceDatabaseError, describe_error, source_session

# auto_error is off so that a missing token gets the same Polish 401 as an invalid one.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


def get_current_user(
    token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> models.User:
    user = None
    if token:
        try:
            user = db.get(models.User, decode_access_token(token))
        except InvalidTokenError:
            pass
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="Wymagane zalogowanie (brak, nieprawidłowy lub wygasły token).",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_roles(*roles: models.UserRole) -> Callable[..., models.User]:
    def check_role(user: models.User = Depends(get_current_user)) -> models.User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Brak uprawnień do tej operacji.")
        return user

    return check_role


# Permission sets of the working roles (ADR-026, ADR-037).
admin_only = Depends(require_roles(models.UserRole.ADMIN))
rule_editors = Depends(require_roles(models.UserRole.ADMIN, models.UserRole.STEWARD))


@contextmanager
def connected_source(db_connection: models.DatabaseConnection) -> Iterator[Connection]:
    uri = decrypt_connection_uri(db_connection.connection_uri_encrypted)
    try:
        with source_session(uri) as source:
            yield source
    except (DBAPIError, SourceDatabaseError) as error:
        # The source is a separate system; its failures are reported as a bad gateway.
        raise HTTPException(status_code=502, detail=describe_error(error)) from error


def to_naive_utc(value: datetime | None) -> datetime | None:
    # Timestamps are stored as naive UTC; aware query parameters are converted to match.
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def time_range_filters(column, date_from: datetime | None, date_to: datetime | None) -> list:
    filters = []
    if date_from is not None:
        filters.append(column >= to_naive_utc(date_from))
    if date_to is not None:
        filters.append(column <= to_naive_utc(date_to))
    return filters


def get_connection_or_404(db: Session, connection_id: int) -> models.DatabaseConnection:
    db_connection = db.get(models.DatabaseConnection, connection_id)
    if not db_connection:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiego połączenia")
    return db_connection


def get_rule_or_404(db: Session, rule_id: int) -> models.ValidationRule:
    db_rule = db.get(models.ValidationRule, rule_id)
    if not db_rule:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiej reguły")
    return db_rule
