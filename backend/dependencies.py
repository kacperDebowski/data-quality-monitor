from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

import models
from crypto import decrypt_connection_uri
from source_db import SourceDatabaseError, describe_error, source_session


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
