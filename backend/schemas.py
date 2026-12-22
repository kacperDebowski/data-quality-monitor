import re
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from crypto import decrypt_connection_uri, decrypt_text, mask_connection_uri
from introspection import SourceTable
from models import (
    CheckType,
    DatabaseConnection,
    DeliveryStatus,
    ExecutionStatus,
    ExecutionTrigger,
    NotificationChannel,
    NotificationChannelType,
    NotificationKind,
    QualityDimension,
    RuleExecutionHistory,
    RuleType,
    UserRole,
    ValidationRule,
)
from webhooks import WebhookUrlError, mask_webhook_url, parse_webhook_url

# --- Users and authentication (ADR-018, ADR-026) ---

# Deliberately simple: delivery is not verified, so a full RFC 5322 parser adds nothing.
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str) -> str:
    email = value.strip().lower()
    if not EMAIL_PATTERN.match(email):
        raise ValueError("Nieprawidłowy adres e-mail.")
    return email


Password = Annotated[str, Field(min_length=8, max_length=128)]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserCreate(BaseModel):
    email: str = Field(..., max_length=255, examples=["steward@example.com"])
    password: Password
    role: UserRole

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return normalize_email(value)


class UserUpdate(BaseModel):
    """Partial update; omitted fields keep their values."""

    model_config = ConfigDict(extra="forbid")

    role: UserRole = None
    is_active: bool = None
    password: Password = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: UserRole
    is_active: bool
    created_at: datetime


# --- Database connections ---


class DatabaseConnectionCreate(BaseModel):
    name: str = Field(..., examples=["Hurtownia produkcyjna"])
    connection_uri: str = Field(
        ..., examples=["postgresql://readonly:secret@127.0.0.1:5433/source_db"]
    )
    dqs_alert_threshold: float | None = Field(
        None,
        ge=0,
        le=1,
        description="Spadek DQS poniżej tej wartości tworzy powiadomienie; null wyłącza alert",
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


class DatabaseConnectionUpdate(BaseModel):
    """Partial update; omitted fields keep their values."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(None, min_length=1, max_length=100)
    dqs_alert_threshold: float | None = Field(
        None,
        ge=0,
        le=1,
        description="Spadek DQS poniżej tej wartości tworzy powiadomienie; null wyłącza alert",
    )

    @model_validator(mode="before")
    @classmethod
    def reject_uri_change(cls, data: Any) -> Any:
        # Rules and their history describe the source they were verified against (ADR-010).
        if isinstance(data, dict) and "connection_uri" in data:
            raise ValueError(
                "Nie można zmienić pola connection_uri. Aby monitorować inną bazę, "
                "dodaj nowe połączenie."
            )
        return data


class DatabaseConnectionResponse(BaseModel):
    id: int
    name: str
    connection_uri: str = Field(..., description="URI z zamaskowanym hasłem")
    dqs_alert_threshold: float | None = None
    created_at: datetime

    @classmethod
    def from_model(cls, connection: DatabaseConnection) -> "DatabaseConnectionResponse":
        return cls(
            id=connection.id,
            name=connection.name,
            connection_uri=mask_connection_uri(
                decrypt_connection_uri(connection.connection_uri_encrypted)
            ),
            dqs_alert_threshold=connection.dqs_alert_threshold,
            created_at=connection.created_at,
        )


class ConnectionTestResponse(BaseModel):
    connection_id: int
    ok: bool
    message: str
    server_version: str | None = None
    duration_ms: int | None = None


# --- Source schema (introspection, ADR-016) ---


class SourceColumnResponse(BaseModel):
    name: str
    data_type: str


class SourceTableResponse(BaseModel):
    schema_name: str
    name: str
    qualified_name: str = Field(..., description="Nazwa do użycia w target_table i ref_table")
    table_type: str
    columns: list[SourceColumnResponse]


class SourceSchemaResponse(BaseModel):
    connection_id: int
    tables: list[SourceTableResponse]

    @classmethod
    def from_tables(cls, connection_id: int, tables: list[SourceTable]) -> "SourceSchemaResponse":
        return cls(
            connection_id=connection_id,
            tables=[
                SourceTableResponse(
                    schema_name=table.schema,
                    name=table.name,
                    qualified_name=f"{table.schema}.{table.name}",
                    table_type=table.table_type,
                    columns=[
                        SourceColumnResponse(name=name, data_type=data_type)
                        for name, data_type in table.columns.items()
                    ],
                )
                for table in tables
            ],
        )


# --- Validation rule parameters (ADR-011, MODEL_API section 1.4) ---


class EmptyParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegexParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pattern: str = Field(..., min_length=1, max_length=1000, examples=["^[0-9]{11}$"])


class RangeParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def validate_bounds(self) -> "RangeParameters":
        if self.min is None and self.max is None:
            raise ValueError("Zakres wymaga podania co najmniej jednej granicy (min lub max).")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("Dolna granica zakresu (min) nie może być większa od górnej (max).")
        return self


class ForeignKeyParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref_table: str = Field(..., min_length=1, max_length=100)
    ref_column: str = Field(..., min_length=1, max_length=100)


PARAMETERS_BY_CHECK_TYPE: dict[CheckType, type[BaseModel]] = {
    CheckType.NULL_CHECK: EmptyParameters,
    CheckType.DUPLICATE: EmptyParameters,
    CheckType.REGEX: RegexParameters,
    CheckType.RANGE: RangeParameters,
    CheckType.FOREIGN_KEY: ForeignKeyParameters,
}

DEFAULT_DIMENSION_BY_CHECK_TYPE: dict[CheckType, QualityDimension] = {
    CheckType.NULL_CHECK: QualityDimension.COMPLETENESS,
    CheckType.DUPLICATE: QualityDimension.UNIQUENESS,
    CheckType.REGEX: QualityDimension.FORMAT,
    CheckType.RANGE: QualityDimension.FORMAT,
    CheckType.FOREIGN_KEY: QualityDimension.CONSISTENCY,
}

POLISH_ERROR_MESSAGES = {
    "missing": "pole wymagane",
    "extra_forbidden": "niedozwolone pole",
}


def describe_validation_errors(error: ValidationError) -> str:
    parts = []
    for item in error.errors():
        if item["type"] == "value_error":
            message = str(item["ctx"]["error"])
        else:
            message = POLISH_ERROR_MESSAGES.get(item["type"], item["msg"])
        location = ".".join(str(part) for part in item["loc"])
        parts.append(f"{location}: {message}" if location else message)
    return "; ".join(parts)


def validate_rule_parameters(check_type: CheckType, parameters: dict[str, Any]) -> dict[str, Any]:
    try:
        validated = PARAMETERS_BY_CHECK_TYPE[check_type].model_validate(parameters)
    except ValidationError as error:
        raise ValueError(
            f"Nieprawidłowe parametry dla typu kontroli {check_type.value}: "
            f"{describe_validation_errors(error)}"
        ) from None
    return validated.model_dump()


# --- Validation rules ---


class ValidationRuleBase(BaseModel):
    database_id: int
    name: str = Field(..., min_length=1, max_length=100, examples=["Brakujące numery PESEL"])
    description: str | None = None
    rule_type: RuleType = RuleType.BUILT_IN
    check_type: CheckType | None = None
    target_table: str = Field(..., min_length=1, max_length=100, examples=["customers"])
    target_column: str | None = Field(None, max_length=100, examples=["pesel"])
    parameters: dict[str, Any] = Field(default_factory=dict)
    custom_sql: str | None = None
    total_sql: str | None = None
    max_anomaly_ratio: float = Field(0.0, ge=0, le=1)
    weight: float = Field(1.0, gt=0)
    interval_minutes: int | None = Field(None, gt=0)
    is_active: bool = True


class ValidationRuleCreate(ValidationRuleBase):
    dimension: QualityDimension | None = Field(
        None,
        description="Dla reguł BUILT_IN domyślnie wynika z check_type (ADR-009) i można go "
        "nadpisać; wymagany dla CUSTOM_SQL.",
    )

    @model_validator(mode="after")
    def validate_rule(self) -> "ValidationRuleCreate":
        if self.rule_type == RuleType.BUILT_IN:
            self._validate_built_in()
        else:
            self._validate_custom_sql()
        return self

    def _validate_built_in(self) -> None:
        if self.check_type is None:
            raise ValueError("Reguła BUILT_IN wymaga podania typu kontroli (check_type).")
        if not self.target_column:
            raise ValueError("Reguła BUILT_IN wymaga podania kolumny docelowej (target_column).")
        if self.custom_sql or self.total_sql:
            raise ValueError("Pola custom_sql i total_sql są dozwolone tylko dla reguł CUSTOM_SQL.")
        self.parameters = validate_rule_parameters(self.check_type, self.parameters)
        if self.dimension is None:
            self.dimension = DEFAULT_DIMENSION_BY_CHECK_TYPE[self.check_type]

    def _validate_custom_sql(self) -> None:
        if not self.custom_sql or not self.custom_sql.strip():
            raise ValueError("Reguła CUSTOM_SQL wymaga podania zapytania (custom_sql).")
        if self.check_type is not None:
            raise ValueError("Reguła CUSTOM_SQL nie może mieć typu kontroli (check_type).")
        if self.parameters:
            raise ValueError("Reguła CUSTOM_SQL nie przyjmuje parametrów (parameters).")
        if self.dimension is None:
            raise ValueError("Reguła CUSTOM_SQL wymaga wybrania wymiaru jakości (dimension).")


# ADR-010 binds a rule to its database, table and column; changing what a rule checks would
# also make its execution history incomparable (trends, statistical detection).
IMMUTABLE_RULE_FIELDS = frozenset(
    {
        "database_id",
        "rule_type",
        "check_type",
        "target_table",
        "target_column",
        "parameters",
        "custom_sql",
        "total_sql",
    }
)


class ValidationRuleUpdate(BaseModel):
    """Partial update; omitted fields keep their values, null is accepted only where allowed."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(None, min_length=1, max_length=100)
    description: str | None = None
    dimension: QualityDimension = None
    max_anomaly_ratio: float = Field(None, ge=0, le=1)
    weight: float = Field(None, gt=0)
    interval_minutes: int | None = Field(
        None, gt=0, description="null wyłącza harmonogram (tylko uruchomienie ręczne)"
    )
    is_active: bool = None

    @model_validator(mode="before")
    @classmethod
    def reject_immutable_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            immutable = sorted(IMMUTABLE_RULE_FIELDS & data.keys())
            if immutable:
                raise ValueError(
                    f"Nie można zmienić pól: {', '.join(immutable)}. "
                    "Aby sprawdzać inne dane, utwórz nową regułę."
                )
        return data


class ValidationRuleResponse(ValidationRuleBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dimension: QualityDimension
    next_run_at: datetime | None = None
    created_at: datetime


# --- Rule execution history ---


class RuleExecutionHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rule_id: int
    execution_time: datetime
    status: ExecutionStatus
    trigger: ExecutionTrigger
    anomaly_count: int | None = None
    rows_scanned: int | None = None
    duration_ms: int | None = None
    anomaly_ratio: float | None = None
    zscore: float | None = None
    is_outlier: bool = False
    error_message: str | None = None


class ValidationRuleListItem(ValidationRuleResponse):
    """Rule on the list with its last execution of any status; null when never run (ADR-041)."""

    last_execution: RuleExecutionHistoryResponse | None = None

    @classmethod
    def from_rule(
        cls, rule: ValidationRule, execution: RuleExecutionHistory | None
    ) -> "ValidationRuleListItem":
        item = cls.model_validate(rule)
        if execution is not None:
            item.last_execution = RuleExecutionHistoryResponse.model_validate(execution)
        return item


# --- Data Quality Score and dashboards (ADR-012, ADR-021) ---


class StatusCounts(BaseModel):
    success: int
    failed: int
    error: int
    never_run: int


class DashboardResponse(BaseModel):
    connection_id: int
    dqs: float | None = Field(None, description="Brak, gdy żadna aktywna reguła nie ma wyniku")
    dimension_scores: dict[QualityDimension, float]
    rules_total: int
    rules_scored: int
    status_counts: StatusCounts
    anomalies_by_category: dict[str, int] = Field(
        ..., description="Anomalie z ostatnich wyników według typu kontroli (custom_sql osobno)"
    )
    last_execution_time: datetime | None = None


class DqsSnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    computed_at: datetime
    dqs: float
    dimension_scores: dict[QualityDimension, float]
    dqs_min: float | None = Field(
        None, description="Minimalne DQS w przedziale; tylko przy parametrze bucket"
    )


class QualityGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    target_table: str
    target_column: str | None = None
    score: float | None = None
    rules_total: int
    rules_scored: int
    failed_rules: int
    anomaly_count: int


class ExecutionLogEntry(RuleExecutionHistoryResponse):
    rule_name: str
    rule_type: RuleType
    check_type: CheckType | None = None
    dimension: QualityDimension
    target_table: str
    target_column: str | None = None


class ExecutionLogResponse(BaseModel):
    total: int
    items: list[ExecutionLogEntry]


# --- Data profiling (ADR-008, ADR-038) ---


class ProfilingRequest(BaseModel):
    table: str = Field(..., min_length=1, max_length=255, examples=["public.customers"])
    column: str | None = Field(
        None, max_length=100, description="Brak oznacza profilowanie wszystkich kolumn tabeli"
    )


class ProfilingQueuedResponse(BaseModel):
    status: str = "queued"
    task_id: str
    target_table: str
    target_column: str | None = None


class ValueFrequency(BaseModel):
    value: str
    count: int


class ProfilingResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    target_table: str
    target_column: str
    profiled_at: datetime
    row_count: int
    null_count: int
    distinct_count: int
    min_value: str | None = None
    max_value: str | None = None
    value_distribution: list[ValueFrequency]
    duration_ms: int


# --- Notifications (ADR-025, ADR-039) ---


class NotificationDeliveryResponse(BaseModel):
    id: int
    channel_id: int
    channel_label: str = Field(..., description="Schemat i host odbiorcy, bez ścieżki i sekretu")
    status: DeliveryStatus
    attempts: int
    last_attempt_at: datetime | None = None
    error_message: str | None = None


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    database_id: int
    rule_id: int | None = None
    kind: NotificationKind
    message: str
    created_at: datetime
    acknowledged_at: datetime | None = None
    deliveries: list[NotificationDeliveryResponse] = Field(
        default_factory=list, description="Dostawy webhookiem (ADR-046)"
    )


# --- Notification channels (webhooks, ADR-046) ---

WEBHOOK_SECRET_MIN_LENGTH = 16
WEBHOOK_URL_MAX_LENGTH = 2000


def check_webhook_url(value: str) -> str:
    try:
        parse_webhook_url(value)
    except WebhookUrlError as error:
        raise ValueError(str(error)) from None
    return value.strip()


def check_kinds(kinds: list[NotificationKind]) -> list[NotificationKind]:
    if len(set(kinds)) != len(kinds):
        raise ValueError("Rodzaje zdarzeń (kinds) nie mogą się powtarzać.")
    return kinds


class NotificationChannelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_type: NotificationChannelType = NotificationChannelType.WEBHOOK
    url: str = Field(..., min_length=1, max_length=WEBHOOK_URL_MAX_LENGTH)
    secret: str = Field(
        ...,
        min_length=WEBHOOK_SECRET_MIN_LENGTH,
        max_length=256,
        description="Klucz podpisu HMAC-SHA256 (X-DQM-Signature); nigdy nie jest zwracany",
    )
    kinds: list[NotificationKind] = Field(..., min_length=1)
    is_active: bool = True

    _url = field_validator("url")(check_webhook_url)
    _kinds = field_validator("kinds")(check_kinds)


class NotificationChannelUpdate(BaseModel):
    """Partial update; an omitted or empty secret keeps the current one."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(None, min_length=1, max_length=WEBHOOK_URL_MAX_LENGTH)
    secret: str | None = Field(None, max_length=256)
    kinds: list[NotificationKind] = Field(None, min_length=1)
    is_active: bool = None

    @model_validator(mode="before")
    @classmethod
    def reject_fixed_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for field in ("channel_type", "database_id"):
                if field in data:
                    raise ValueError(f"Nie można zmienić pola {field}; utwórz nowy kanał.")
            for field in ("url", "kinds", "is_active"):
                if field in data and data[field] is None:
                    raise ValueError(f"Pole {field} nie może być puste.")
        return data

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        return check_webhook_url(value)

    @field_validator("kinds")
    @classmethod
    def validate_kinds(cls, value: list[NotificationKind]) -> list[NotificationKind]:
        return check_kinds(value)

    @field_validator("secret")
    @classmethod
    def validate_secret(cls, value: str | None) -> str | None:
        if not value:
            return None
        if len(value) < WEBHOOK_SECRET_MIN_LENGTH:
            raise ValueError(
                f"Sekret musi mieć co najmniej {WEBHOOK_SECRET_MIN_LENGTH} znaków "
                "albo pozostać pusty (bez zmian)."
            )
        return value


class NotificationChannelResponse(BaseModel):
    id: int
    database_id: int
    channel_type: NotificationChannelType
    url_label: str = Field(..., description="Schemat i host odbiorcy, bez ścieżki i sekretu")
    kinds: list[NotificationKind]
    is_active: bool
    created_at: datetime

    @classmethod
    def from_model(cls, channel: NotificationChannel) -> "NotificationChannelResponse":
        return cls(
            id=channel.id,
            database_id=channel.database_id,
            channel_type=channel.channel_type,
            url_label=channel_label(channel),
            kinds=channel.kinds,
            is_active=channel.is_active,
            created_at=channel.created_at,
        )


def channel_label(channel: NotificationChannel) -> str:
    return mask_webhook_url(decrypt_text(channel.url_encrypted, "adresu kanału"))


class ChannelTestResponse(BaseModel):
    channel_id: int
    ok: bool
    message: str
    status_code: int | None = None
    duration_ms: int | None = None


class DeleteResponse(BaseModel):
    status: str
    message: str
