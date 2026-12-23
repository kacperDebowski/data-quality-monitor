import enum
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

from database import Base


def utc_now() -> datetime:
    # Columns are TIMESTAMP WITHOUT TIME ZONE holding UTC, so the tzinfo is dropped.
    return datetime.now(UTC).replace(tzinfo=None)


# Enum columns store member names (e.g. BUILT_IN) in PostgreSQL; the API exposes member values.


class RuleType(enum.Enum):
    BUILT_IN = "built_in"
    CUSTOM_SQL = "custom_sql"


class CheckType(enum.Enum):
    NULL_CHECK = "null_check"
    DUPLICATE = "duplicate"
    REGEX = "regex"
    RANGE = "range"
    FOREIGN_KEY = "foreign_key"


class QualityDimension(enum.Enum):
    COMPLETENESS = "completeness"
    UNIQUENESS = "uniqueness"
    CONSISTENCY = "consistency"
    FORMAT = "format"


class ExecutionStatus(enum.Enum):
    SUCCESS = "success"  # anomaly ratio within the rule threshold
    FAILED = "failed"  # anomaly ratio above the rule threshold
    ERROR = "error"  # engine or connection error; excluded from DQS (ADR-022)


class ExecutionTrigger(enum.Enum):
    MANUAL = "manual"
    SCHEDULED = "scheduled"


class NotificationKind(enum.Enum):
    DQS_BELOW_THRESHOLD = "dqs_below_threshold"
    RULE_FAILED = "rule_failed"
    STATISTICAL_OUTLIER = "statistical_outlier"


class NotificationChannelType(enum.Enum):
    WEBHOOK = "webhook"


class DeliveryStatus(enum.Enum):
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"


# Final role set (ADR-044); permissions as in ADR-037 to ADR-039.
class UserRole(enum.Enum):
    ADMIN = "admin"  # users, connections and rules
    STEWARD = "steward"  # rules and their execution
    VIEWER = "viewer"  # read-only access


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    # Stored lower-cased by the API, so the unique index is effectively case-insensitive.
    email = Column(String(255), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(Enum(UserRole), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime, nullable=False, default=utc_now)


class DatabaseConnection(Base):
    __tablename__ = "database_connections"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    # Fernet ciphertext of the source URI (ADR-017); use crypto.decrypt_connection_uri to read it.
    connection_uri_encrypted = Column(Text, nullable=False)
    # DQS below this value raises DQS_BELOW_THRESHOLD; NULL disables the alert (ADR-039).
    dqs_alert_threshold = Column(Float, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    rules = relationship("ValidationRule", back_populates="database", cascade="all, delete-orphan")
    dqs_snapshots = relationship(
        "DqsSnapshot", back_populates="database", cascade="all, delete-orphan"
    )
    profiling_results = relationship(
        "ProfilingResult", back_populates="database", cascade="all, delete-orphan"
    )
    notifications = relationship(
        "Notification", back_populates="database", cascade="all, delete-orphan"
    )
    notification_channels = relationship(
        "NotificationChannel", back_populates="database", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "dqs_alert_threshold IS NULL OR "
            "(dqs_alert_threshold >= 0 AND dqs_alert_threshold <= 1)",
            name="ck_database_connections_dqs_alert_threshold_range",
        ),
    )


class ValidationRule(Base):
    __tablename__ = "validation_rules"
    __table_args__ = (
        # Mirrors the Pydantic validation, so rows written outside the API stay consistent.
        CheckConstraint(
            "(rule_type = 'BUILT_IN' AND check_type IS NOT NULL) OR "
            "(rule_type = 'CUSTOM_SQL' AND check_type IS NULL AND custom_sql IS NOT NULL)",
            name="ck_validation_rules_type_consistency",
        ),
        CheckConstraint(
            "max_anomaly_ratio >= 0 AND max_anomaly_ratio <= 1",
            name="ck_validation_rules_max_anomaly_ratio_range",
        ),
        CheckConstraint("weight > 0", name="ck_validation_rules_weight_positive"),
        CheckConstraint(
            "interval_minutes IS NULL OR interval_minutes > 0",
            name="ck_validation_rules_interval_positive",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    database_id = Column(Integer, ForeignKey("database_connections.id"), nullable=False)

    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    rule_type = Column(Enum(RuleType), nullable=False, default=RuleType.BUILT_IN)
    check_type = Column(Enum(CheckType), nullable=True)
    dimension = Column(Enum(QualityDimension), nullable=False)

    target_table = Column(String(100), nullable=False)
    target_column = Column(String(100), nullable=True)
    # Check-specific settings (regex pattern, range bounds, reference table), ADR-011.
    parameters = Column(JSON, nullable=False, default=dict, server_default=text("'{}'"))

    custom_sql = Column(Text, nullable=True)
    # Optional denominator query for CUSTOM_SQL rules (ADR-023).
    total_sql = Column(Text, nullable=True)

    max_anomaly_ratio = Column(Float, nullable=False, default=0.0, server_default=text("0"))
    weight = Column(Float, nullable=False, default=1.0, server_default=text("1"))
    # NULL means the rule is run manually only (ADR-024).
    interval_minutes = Column(Integer, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    next_run_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=utc_now)

    database = relationship("DatabaseConnection", back_populates="rules")
    executions = relationship(
        "RuleExecutionHistory", back_populates="rule", cascade="all, delete-orphan"
    )
    notifications = relationship(
        "Notification", back_populates="rule", cascade="all, delete-orphan"
    )


class RuleExecutionHistory(Base):
    __tablename__ = "rule_execution_history"
    # Supports "latest execution per rule" lookups used by DQS and dashboards.
    __table_args__ = (Index("ix_rule_execution_history_rule_time", "rule_id", "execution_time"),)

    id = Column(Integer, primary_key=True, index=True)
    rule_id = Column(Integer, ForeignKey("validation_rules.id"), nullable=False)

    execution_time = Column(DateTime, default=utc_now)
    status = Column(Enum(ExecutionStatus), nullable=False)
    trigger = Column(
        Enum(ExecutionTrigger),
        nullable=False,
        default=ExecutionTrigger.MANUAL,
        server_default=ExecutionTrigger.MANUAL.name,
    )

    anomaly_count = Column(Integer, nullable=True)
    rows_scanned = Column(Integer, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    anomaly_ratio = Column(Float, nullable=True)

    # Statistical anomaly detection on the history of anomaly_ratio (ADR-008, ADR-021).
    zscore = Column(Float, nullable=True)
    is_outlier = Column(Boolean, nullable=False, default=False, server_default=text("false"))

    error_message = Column(Text, nullable=True)

    rule = relationship("ValidationRule", back_populates="executions")


class DqsSnapshot(Base):
    """Data Quality Score of a database after a rule execution; the basis of trends (ADR-021)."""

    __tablename__ = "dqs_snapshots"
    __table_args__ = (Index("ix_dqs_snapshots_database_computed", "database_id", "computed_at"),)

    id = Column(Integer, primary_key=True)
    database_id = Column(Integer, ForeignKey("database_connections.id"), nullable=False)
    computed_at = Column(DateTime, nullable=False, default=utc_now)
    dqs = Column(Float, nullable=False)
    # Score per quality dimension, keyed by QualityDimension value; only scored dimensions.
    dimension_scores = Column(JSON, nullable=False, default=dict)

    database = relationship("DatabaseConnection", back_populates="dqs_snapshots")


class ProfilingResult(Base):
    """Statistics of one source column from a profiling run (ADR-008, ADR-038)."""

    __tablename__ = "profiling_results"
    # Supports "latest result per column" lookups.
    __table_args__ = (
        Index(
            "ix_profiling_results_lookup",
            "database_id",
            "target_table",
            "target_column",
            "profiled_at",
        ),
    )

    id = Column(Integer, primary_key=True)
    database_id = Column(Integer, ForeignKey("database_connections.id"), nullable=False)
    target_table = Column(String(255), nullable=False)
    target_column = Column(String(100), nullable=False)
    profiled_at = Column(DateTime, nullable=False, default=utc_now)

    row_count = Column(Integer, nullable=False)
    null_count = Column(Integer, nullable=False)
    distinct_count = Column(Integer, nullable=False)
    # Text representations; NULL for types without an ordering (e.g. boolean, json).
    min_value = Column(Text, nullable=True)
    max_value = Column(Text, nullable=True)
    # Most frequent non-NULL values: [{"value": "...", "count": n}, ...].
    value_distribution = Column(JSON, nullable=False, default=list)
    duration_ms = Column(Integer, nullable=False)

    database = relationship("DatabaseConnection", back_populates="profiling_results")


class Notification(Base):
    """Notification event for data stewards; delivered outside the app by webhooks (ADR-046)."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_database_created", "database_id", "created_at"),)

    id = Column(Integer, primary_key=True)
    database_id = Column(Integer, ForeignKey("database_connections.id"), nullable=False)
    # NULL for database-level events such as DQS_BELOW_THRESHOLD.
    rule_id = Column(Integer, ForeignKey("validation_rules.id"), nullable=True)
    kind = Column(Enum(NotificationKind), nullable=False)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    acknowledged_at = Column(DateTime, nullable=True)

    database = relationship("DatabaseConnection", back_populates="notifications")
    rule = relationship("ValidationRule", back_populates="notifications")
    deliveries = relationship(
        "NotificationDelivery", back_populates="notification", cascade="all, delete-orphan"
    )


class NotificationChannel(Base):
    """External delivery target of a database's notifications (ADR-046)."""

    __tablename__ = "notification_channels"

    id = Column(Integer, primary_key=True)
    database_id = Column(
        Integer,
        ForeignKey("database_connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    channel_type = Column(Enum(NotificationChannelType), nullable=False)
    # Fernet ciphertexts like connection_uri (ADR-017); never returned by the API.
    url_encrypted = Column(Text, nullable=False)
    secret_encrypted = Column(Text, nullable=False)
    # NotificationKind values the channel receives; validated by the API schemas.
    kinds = Column(JSON, nullable=False, default=list)
    is_active = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at = Column(DateTime, nullable=False, default=utc_now)

    database = relationship("DatabaseConnection", back_populates="notification_channels")
    deliveries = relationship(
        "NotificationDelivery", back_populates="channel", cascade="all, delete-orphan"
    )


class NotificationDelivery(Base):
    """One notification sent to one channel, with its attempts (ADR-046)."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("notification_id", "channel_id", name="uq_notification_deliveries_pair"),
    )

    id = Column(Integer, primary_key=True)
    notification_id = Column(
        Integer, ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False
    )
    channel_id = Column(
        Integer,
        ForeignKey("notification_channels.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = Column(Enum(DeliveryStatus), nullable=False, default=DeliveryStatus.PENDING)
    attempts = Column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at = Column(DateTime, nullable=False, default=utc_now)
    last_attempt_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    # Polish, shown to users; never contains the target address or the response body.
    error_message = Column(Text, nullable=True)

    notification = relationship("Notification", back_populates="deliveries")
    channel = relationship("NotificationChannel", back_populates="deliveries")
