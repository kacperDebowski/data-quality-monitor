from collections.abc import Iterator
from contextlib import asynccontextmanager, contextmanager

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

import models
import schemas
from celery_worker import execute_validation_rule
from config import get_settings
from crypto import ConnectionUriDecryptionError, decrypt_connection_uri, encrypt_connection_uri
from database import SessionLocal, get_db
from introspection import IdentifierError, fetch_tables, verify_rule_identifiers
from source_db import SourceDatabaseError, describe_error, source_session

# --- KONFIGURACJA HARMONOGRAMU (APSCHEDULER) ---


def trigger_scheduled_rules():
    """Funkcja wywoływana cyklicznie przez APScheduler – zleca wykonanie wszystkich reguł."""
    db = SessionLocal()
    try:
        rules = db.query(models.ValidationRule).all()
        for rule in rules:
            # Wysyłamy zadanie asynchronicznie do kolejki Redis/Celery
            execute_validation_rule.delay(rule.id, models.ExecutionTrigger.SCHEDULED.value)
    finally:
        db.close()


scheduler = BackgroundScheduler()
# Ustawiamy cykliczne uruchamianie wszystkich reguł co 5 minut
scheduler.add_job(
    trigger_scheduled_rules, "interval", minutes=5, id="run_all_rules_job", replace_existing=True
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.start()
    yield
    # Zatrzymujemy harmonogram przy wyłączeniu serwera
    scheduler.shutdown()


app = FastAPI(
    title="Data Quality Monitor API",
    description="API do zarządzania regułami jakości danych (Praca Inżynierska)",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ConnectionUriDecryptionError)
def handle_decryption_error(request: Request, exc: ConnectionUriDecryptionError) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": str(exc)})


@contextmanager
def connected_source(db_connection: models.DatabaseConnection) -> Iterator[Connection]:
    uri = decrypt_connection_uri(db_connection.connection_uri_encrypted)
    try:
        with source_session(uri) as source:
            yield source
    except (DBAPIError, SourceDatabaseError) as error:
        # The source is a separate system; its failures are reported as a bad gateway.
        raise HTTPException(status_code=502, detail=describe_error(error)) from error


def get_connection_or_404(db: Session, connection_id: int) -> models.DatabaseConnection:
    db_connection = db.get(models.DatabaseConnection, connection_id)
    if not db_connection:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiego połączenia")
    return db_connection


# ---------------------------------------------------------
# ENDPOINTY: ZARZĄDZANIE POŁĄCZENIAMI (DATABASE CONNECTIONS)
# ---------------------------------------------------------


@app.post("/connections/", response_model=schemas.DatabaseConnectionResponse, tags=["Connections"])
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


@app.get(
    "/connections/", response_model=list[schemas.DatabaseConnectionResponse], tags=["Connections"]
)
def read_connections(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """Zwraca listę wszystkich zapisanych połączeń."""
    connections = db.query(models.DatabaseConnection).offset(skip).limit(limit).all()
    return [schemas.DatabaseConnectionResponse.from_model(c) for c in connections]


@app.get(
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


@app.delete("/connections/{connection_id}", tags=["Connections"])
def delete_connection(connection_id: int, db: Session = Depends(get_db)):
    """Usuwa połączenie wraz z przypisanymi regułami."""
    db_connection = (
        db.query(models.DatabaseConnection)
        .filter(models.DatabaseConnection.id == connection_id)
        .first()
    )
    if not db_connection:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiego połączenia")

    db.delete(db_connection)
    db.commit()
    return {"status": "success", "message": f"Połączenie {connection_id} usunięte"}


# ---------------------------------------------------------
# ENDPOINTY: ZARZĄDZANIE REGUŁAMI (VALIDATION RULES)
# ---------------------------------------------------------


@app.post("/rules/", response_model=schemas.ValidationRuleResponse, tags=["Rules"])
def create_rule(rule: schemas.ValidationRuleCreate, db: Session = Depends(get_db)):
    """Dodaje nową regułę walidacyjną."""
    db_connection = (
        db.query(models.DatabaseConnection)
        .filter(models.DatabaseConnection.id == rule.database_id)
        .first()
    )
    if not db_connection:
        raise HTTPException(status_code=404, detail="Baza danych o podanym ID nie istnieje")

    with connected_source(db_connection) as source:
        try:
            resolved = verify_rule_identifiers(source, rule)
        except IdentifierError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    values = rule.model_dump()
    # Stored schema-qualified, so the rule keeps pointing at the table that was verified.
    values["target_table"] = resolved.target_table
    if resolved.ref_table:
        values["parameters"] = {**values["parameters"], "ref_table": resolved.ref_table}
    db_rule = models.ValidationRule(**values)
    db.add(db_rule)
    db.commit()
    db.refresh(db_rule)
    return db_rule


@app.get("/rules/", response_model=list[schemas.ValidationRuleResponse], tags=["Rules"])
def read_rules(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """Zwraca listę wszystkich skonfigurowanych reguł."""
    return db.query(models.ValidationRule).offset(skip).limit(limit).all()


@app.delete("/rules/{rule_id}", tags=["Rules"])
def delete_rule(rule_id: int, db: Session = Depends(get_db)):
    """Usuwa regułę sprawdzającą i historię jej wykonań."""
    db_rule = db.query(models.ValidationRule).filter(models.ValidationRule.id == rule_id).first()
    if not db_rule:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiej reguły")

    db.delete(db_rule)
    db.commit()
    return {"status": "success", "message": f"Reguła {rule_id} usunięta"}


# ---------------------------------------------------------
# NOWE ENDPOINTY (FAZA 2): WYKONYWANIE REGUŁ I HISTORIA
# ---------------------------------------------------------


@app.post("/rules/{rule_id}/execute", tags=["Execution & History"])
def run_rule_now(rule_id: int, db: Session = Depends(get_db)):
    """Zleca natychmiastowe wykonanie reguły walidacyjnej w tle przez Celery."""
    db_rule = db.query(models.ValidationRule).filter(models.ValidationRule.id == rule_id).first()
    if not db_rule:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiej reguły")

    # Wywołanie .delay() wrzuca zadanie do Redisa i natychmiast zwraca odpowiedź HTTP
    task = execute_validation_rule.delay(rule_id, models.ExecutionTrigger.MANUAL.value)
    return {
        "status": "queued",
        "message": f"Reguła {rule_id} została przekazana do wykonania w tle.",
        "task_id": task.id,
    }


@app.get(
    "/rules/{rule_id}/history",
    response_model=list[schemas.RuleExecutionHistoryResponse],
    tags=["Execution & History"],
)
def get_rule_history(rule_id: int, limit: int = 50, db: Session = Depends(get_db)):
    """Zwraca historię wykonań dla konkretnej reguły (od najnowszych)."""
    db_rule = db.query(models.ValidationRule).filter(models.ValidationRule.id == rule_id).first()
    if not db_rule:
        raise HTTPException(status_code=404, detail="Nie znaleziono takiej reguły")

    history = (
        db.query(models.RuleExecutionHistory)
        .filter(models.RuleExecutionHistory.rule_id == rule_id)
        .order_by(models.RuleExecutionHistory.execution_time.desc())
        .limit(limit)
        .all()
    )
    return history
