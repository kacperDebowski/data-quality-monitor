from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

import models
import schemas
from crypto import encrypt_connection_uri
from database import get_db
from dependencies import connected_source, get_connection_or_404
from introspection import fetch_tables

router = APIRouter()


@router.post(
    "/connections/", response_model=schemas.DatabaseConnectionResponse, tags=["Connections"]
)
def create_connection(connection: schemas.DatabaseConnectionCreate, db: Session = Depends(get_db)):
    """Dodaje nowe połączenie do bazy danych."""
    db_connection = models.DatabaseConnection(
        name=connection.name,
        connection_uri_encrypted=encrypt_connection_uri(connection.connection_uri),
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
    connections = db.query(models.DatabaseConnection).offset(skip).limit(limit).all()
    return [schemas.DatabaseConnectionResponse.from_model(c) for c in connections]


@router.get(
    "/connections/{connection_id}/schema",
    response_model=schemas.SourceSchemaResponse,
    tags=["Connections"],
)
def read_connection_schema(connection_id: int, db: Session = Depends(get_db)):
    """Zwraca tabele i kolumny bazy źródłowej dostępne dla konta połączenia (ADR-016)."""
    db_connection = get_connection_or_404(db, connection_id)
    with connected_source(db_connection) as source:
        tables = fetch_tables(source)
    return schemas.SourceSchemaResponse.from_tables(connection_id, tables)


@router.delete("/connections/{connection_id}", tags=["Connections"])
def delete_connection(connection_id: int, db: Session = Depends(get_db)):
    """Usuwa połączenie wraz z przypisanymi regułami."""
    db_connection = get_connection_or_404(db, connection_id)
    db.delete(db_connection)
    db.commit()
    return {"status": "success", "message": f"Połączenie {connection_id} usunięte"}
