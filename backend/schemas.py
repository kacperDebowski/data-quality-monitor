from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from models import RuleType, ExecutionStatus # <-- Zaktualizowany import o ExecutionStatus

# --- Schematy dla Połączeń z Bazą (Database Connection) ---

class DatabaseConnectionBase(BaseModel):
    name: str = Field(..., example="Hurtownia Produkcyjna - Snowflake")
    connection_uri: str = Field(..., example="postgresql://admin:adminpassword@localhost:5432/data_quality_db")

class DatabaseConnectionCreate(DatabaseConnectionBase):
    pass

class DatabaseConnectionResponse(DatabaseConnectionBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True


# --- Schematy dla Reguł Walidacyjnych (Validation Rule) ---

class ValidationRuleBase(BaseModel):
    database_id: int
    name: str = Field(..., example="Sprawdzenie pustych opisów reguł")
    description: Optional[str] = None
    rule_type: RuleType = RuleType.BUILT_IN
    target_table: str = Field(..., example="validation_rules")
    target_column: Optional[str] = Field(None, example="description")
    custom_sql: Optional[str] = None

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
    result_value: Optional[int] = None
    error_message: Optional[str] = None

    class Config:
        from_attributes = True