import time

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

import models
import schemas
from crypto import decrypt_connection_uri, encrypt_connection_uri
from database import get_db
from dependencies import (
    admin_only,
    connected_source,
    get_connection_or_404,
    get_current_user,
    rule_editors,
)
from introspection import fetch_tables
from source_db import SourceDatabaseError, describe_error, source_session

# Shorter than the rule statement_timeout, so an unreachable host does not block the UI for long.
CONNECTION_TEST_TIMEOUT_SECONDS = 5

router = APIRouter(dependencies=[Depends(get_current_user)])


@router.post(
    "/connections/",
    response_model=schemas.DatabaseConnectionResponse,
    tags=["Connections"],
    dependencies=[admin_only],
)
def create_connection(connection: schemas.DatabaseConnectionCreate, db: Session = Depends(get_db)):
    """Dodaje nowe połączenie do bazy danych."""
    db_connection = models.DatabaseConnection(
        name=connection.name,
        connection_uri_encrypted=encrypt_connection_uri(connection.connection_uri),
        dqs_alert_threshold=connection.dqs_alert_threshold,
    )
    db.add(db_connection)
    db.commit()
    db.refresh(db_connection)
    return schemas.DatabaseConnectionResponse.from_model(db_connection)


@router.get(
    "/connections/", response_model=list[schemas.DatabaseConnectionResponse], tags=["Connections"]
)
def read_connections(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """Zwraca listę wszystkich zapisanych połączeń."""
    # Without ORDER BY PostgreSQL may move an updated row to the end of the list.
    connections = (
        db.query(models.DatabaseConnection)
        .order_by(models.DatabaseConnection.id)
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [schemas.DatabaseConnectionResponse.from_model(c) for c in connections]


@router.get(
    "/connections/{connection_id}",
    response_model=schemas.DatabaseConnectionResponse,
    tags=["Connections"],
)
def read_connection(connection_id: int, db: Session = Depends(get_db)):
    """Zwraca szczegóły połączenia z zamaskowanym hasłem."""
    return schemas.DatabaseConnectionResponse.from_model(get_connection_or_404(db, connection_id))


@router.patch(
    "/connections/{connection_id}",
    response_model=schemas.DatabaseConnectionResponse,
    tags=["Connections"],
    dependencies=[admin_only],
)
def update_connection(
    connection_id: int, changes: schemas.DatabaseConnectionUpdate, db: Session = Depends(get_db)
):
    """Zmienia nazwę połączenia lub próg alertu DQS (null wyłącza alert)."""
    db_connection = get_connection_or_404(db, connection_id)
    for field, value in changes.model_dump(exclude_unset=True).items():
        setattr(db_connection, field, value)
    db.commit()
    db.refresh(db_connection)
    return schemas.DatabaseConnectionResponse.from_model(db_connection)


@router.post(
    "/connections/{connection_id}/test",
    response_model=schemas.ConnectionTestResponse,
    tags=["Connections"],
    dependencies=[rule_editors],
)
def check_connection(connection_id: int, db: Session = Depends(get_db)):
    """Sprawdza, czy baza źródłowa jest dostępna; niedostępność to wynik testu, nie błąd."""
    db_connection = get_connection_or_404(db, connection_id)
    uri = decrypt_connection_uri(db_connection.connection_uri_encrypted)
    started = time.perf_counter()
    try:
        with source_session(uri, CONNECTION_TEST_TIMEOUT_SECONDS) as source:
            server_version = source.scalar(text("SHOW server_version"))
    except (DBAPIError, SourceDatabaseError) as error:
        return schemas.ConnectionTestResponse(
            connection_id=connection_id, ok=False, message=describe_error(error)
        )
    return schemas.ConnectionTestResponse(
        connection_id=connection_id,
        ok=True,
        message="Połączenie z bazą źródłową działa.",
        server_version=server_version,
        duration_ms=round((time.perf_counter() - started) * 1000),
    )


@router.get(
    "/connections/{connection_id}/schema",
    response_model=schemas.SourceSchemaResponse,
    tags=["Connections"],
    # Connects to the source and reveals its structure, so it is not an ordinary read.
    dependencies=[rule_editors],
)
def read_connection_schema(connection_id: int, db: Session = Depends(get_db)):
    """Zwraca tabele i kolumny bazy źródłowej dostępne dla konta połączenia (ADR-016)."""
    db_connection = get_connection_or_404(db, connection_id)
    with connected_source(db_connection) as source:
        tables = fetch_tables(source)
    return schemas.SourceSchemaResponse.from_tables(connection_id, tables)


@router.delete("/connections/{connection_id}", tags=["Connections"], dependencies=[admin_only])
def delete_connection(connection_id: int, db: Session = Depends(get_db)):
    """Usuwa połączenie wraz z przypisanymi regułami."""
    db_connection = get_connection_or_404(db, connection_id)
    db.delete(db_connection)
    db.commit()
    return {"status": "success", "message": f"Połączenie {connection_id} usunięte"}
