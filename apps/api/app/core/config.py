"""Application settings, read from environment variables and the root .env file."""

from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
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

    # Sign-in sessions (HttpOnly cookie holding a random token).
    session_cookie_name: str = "pbw_session"
    session_ttl_hours: int = 12
    # None = automatic: Secure cookies in production (HTTPS), plain in development (http://localhost).
    session_cookie_secure: bool | None = None

    # Brute-force protection.
    login_max_attempts: int = 5
    login_lock_minutes: int = 15

    # The company's local time zone: decides what "today" means for follow-ups (IANA name).
    company_timezone: str = "Africa/Cairo"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [o.strip().rstrip("/") for o in value.split(",") if o.strip()]
        return value

    @field_validator("company_timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"Unknown time zone {value!r} (use a name like Africa/Cairo)") from None
        return value

    @property
    def company_tz(self) -> ZoneInfo:
        return ZoneInfo(self.company_timezone)

    @field_validator("session_cookie_secure", mode="before")
    @classmethod
    def _empty_is_auto(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @property
    def cookie_secure(self) -> bool:
        return self.app_env == "production" if self.session_cookie_secure is None else self.session_cookie_secure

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
