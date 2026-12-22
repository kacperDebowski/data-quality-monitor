from functools import lru_cache
from pathlib import Path
from typing import Annotated

from cryptography.fernet import Fernet
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# A single .env in the repository root is shared with docker-compose.
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
JWT_SECRET_MIN_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

    database_url: str
    fernet_key: str
    redis_url: str = "redis://127.0.0.1:6379/0"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    # Server-side limit for every query sent to a source database (ADR-016).
    source_statement_timeout_seconds: int = Field(30, gt=0)
    # HS256 signing key for access tokens (ADR-018).
    jwt_secret_key: str
    access_token_expire_minutes: int = Field(60, gt=0)
    # Base address of the web app, used for links in webhook payloads (ADR-046).
    app_base_url: str = "http://localhost:5173"
    # Development only: lets webhooks target loopback and private addresses (SSRF guard, ADR-048).
    webhook_allow_private_targets: bool = False

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("fernet_key")
    @classmethod
    def validate_fernet_key(cls, value: str) -> str:
        try:
            Fernet(value)
        except ValueError:
            raise ValueError(
                "FERNET_KEY musi być kluczem Fernet (32 bajty w base64 URL-safe). "
                'Wygeneruj go poleceniem: python -c "from cryptography.fernet import Fernet; '
                'print(Fernet.generate_key().decode())"'
            ) from None
        return value

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret_key(cls, value: str) -> str:
        # RFC 7518 requires an HS256 key of at least 256 bits; 32 characters is the floor.
        if len(value) < JWT_SECRET_MIN_LENGTH:
            raise ValueError(
                f"JWT_SECRET_KEY musi mieć co najmniej {JWT_SECRET_MIN_LENGTH} znaki. "
                'Wygeneruj go poleceniem: python -c "import secrets; '
                'print(secrets.token_urlsafe(48))"'
            )
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
