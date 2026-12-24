"""Application settings, read from environment variables and the root .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

from app import __version__

# apps/api/app/core/config.py -> repository root
ROOT_DIR = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PrimeBitWeb AI Company OS"
    app_env: Literal["development", "test", "production"] = "development"
    app_version: str = __version__
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    api_prefix: str = "/api/v1"

    # Comma-separated in .env, e.g. CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # psycopg 3 driver: works on Windows without build tools.
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/primebitweb"
    db_connect_timeout: int = 3

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [o.strip().rstrip("/") for o in value.split(",") if o.strip()]
        return value

    @property
    def database_url_safe(self) -> str:
        """Database URL with the password hidden, safe for logs."""
        try:
            return make_url(self.database_url).render_as_string(hide_password=True)
        except Exception:  # malformed URL: never echo it back
            return "<invalid DATABASE_URL>"


@lru_cache
def get_settings() -> Settings:
    return Settings()
