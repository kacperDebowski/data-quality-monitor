from sqlalchemy import create_engine, text

from models import CheckType, RuleType, ValidationRule


def build_validation_query(rule: ValidationRule) -> str:
    """Buduje zapytanie SQL na podstawie konfiguracji reguły."""
    if rule.rule_type == RuleType.CUSTOM_SQL:
        if not rule.custom_sql:
            raise ValueError("Reguła typu CUSTOM_SQL wymaga podania zapytania w polu custom_sql.")
        return rule.custom_sql

    # Other check types are implemented by the Strategy-based engine (step 5 of MODEL_API).
    if rule.check_type != CheckType.NULL_CHECK:
        check_name = rule.check_type.value if rule.check_type else "brak"
        raise ValueError(f"Typ kontroli {check_name} nie jest jeszcze obsługiwany przez silnik.")

    if not rule.target_column:
        raise ValueError("Reguła BUILT_IN wymaga podania docelowej kolumny (target_column).")

    return f"SELECT COUNT(*) FROM {rule.target_table} WHERE {rule.target_column} IS NULL;"


def run_validation_query(connection_uri: str, query: str) -> int:
    """
    Łączy się z docelową bazą danych, wykonuje zapytanie agregujące
    i zwraca liczbę znalezionych anomalii (błędnych wierszy).
    """
    # Tworzymy tymczasowy silnik połączenia z bazą docelową
    target_engine = create_engine(connection_uri, pool_pre_ping=True)
    try:
        with target_engine.connect() as connection:
            result = connection.execute(text(query))
            invalid_count = result.scalar()
            return int(invalid_count or 0)
    finally:
        # Zawsze zamykamy pulę połączeń po zakończeniu testu, aby nie obciążać bazy klienta
        target_engine.dispose()
