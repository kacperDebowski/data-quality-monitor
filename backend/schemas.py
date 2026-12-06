from datetime import datetime

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from crypto import decrypt_connection_uri, mask_connection_uri
from models import DatabaseConnection, ExecutionStatus, RuleType

# --- Schematy dla Połączeń z Bazą (Database Connection) ---


class DatabaseConnectionCreate(BaseModel):
    name: str = Field(..., examples=["Hurtownia produkcyjna"])
    connection_uri: str = Field(
        ..., examples=["postgresql://readonly:secret@127.0.0.1:5433/source_db"]
    )

    @field_validator("connection_uri")
    @classmethod
    def validate_connection_uri(cls, value: str) -> str:
        try:
            url = make_url(value)
        except ArgumentError:
            raise ValueError("Nieprawidłowy format adresu URI połączenia.") from None
        # Only PostgreSQL sources are supported (ADR-015).
        if url.get_backend_name() != "postgresql":
            raise ValueError("Obsługiwane są wyłącznie bazy PostgreSQL (postgresql://...).")
        return value


class DatabaseConnectionResponse(BaseModel):
    id: int
    name: str
    connection_uri: str = Field(..., description="URI z zamaskowanym hasłem")
    created_at: datetime

    @classmethod
    def from_model(cls, connection: DatabaseConnection) -> "DatabaseConnectionResponse":
        return cls(
            id=connection.id,
            name=connection.name,
            connection_uri=mask_connection_uri(
                decrypt_connection_uri(connection.connection_uri_encrypted)
            ),
            created_at=connection.created_at,
        )


# --- Schematy dla Reguł Walidacyjnych (Validation Rule) ---


class ValidationRuleBase(BaseModel):
    database_id: int
    name: str = Field(..., example="Sprawdzenie pustych opisów reguł")
    description: str | None = None
    rule_type: RuleType = RuleType.BUILT_IN
    target_table: str = Field(..., example="validation_rules")
    target_column: str | None = Field(None, example="description")
    custom_sql: str | None = None


class ValidationRuleCreate(ValidationRuleBase):
    pass


class ValidationRuleResponse(ValidationRuleBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True


# --- NOWE: Schematy dla Historii Wykonań (Rule Execution History) ---


class RuleExecutionHistoryResponse(BaseModel):
    id: int
    rule_id: int
    execution_time: datetime
    status: ExecutionStatus
    result_value: int | None = None
    error_message: str | None = None

    class Config:
        from_attributes = True
