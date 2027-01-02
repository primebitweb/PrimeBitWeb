"""Application settings, read from environment variables and the root .env file."""

import re
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

from app import __version__

# apps/api/app/core/config.py -> repository root
ROOT_DIR = Path(__file__).resolve().parents[4]


WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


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

    # Printed at the top of quotations (Phase 10.2). Leave a value empty to hide it.
    company_name: str = "PrimeBitWeb"
    company_website: str = "https://primebitweb.github.io"
    company_email: str = ""
    company_phone: str = ""
    company_address: str = ""
    # Printed on invoices under "How to pay" (bank account, InstaPay address…). Empty = not printed.
    company_payment_info: str = ""

    # Email (Phase 11.2): an SMTP account the system sends from (e.g. Gmail with an app password).
    # The password stays in .env and is never returned by the API or written to logs.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""   # empty = smtp_username
    smtp_from_name: str = "PrimeBitWeb"
    smtp_timeout_seconds: int = 20
    app_url: str = "http://localhost:3000"   # links in emails open this address; also allowed as a browser origin

    # Reading the inbox (Phase 15.2): replies, "إلغاء" / unsubscribe answers and bounces to the AI employees' emails.
    # Read-only over IMAP (nothing is marked, moved or deleted). Off until INBOX_READ=true. The account defaults to the
    # SMTP one (a Gmail app password works for both); IMAP_HOST defaults to imap.gmail.com for smtp.gmail.com.
    inbox_read: bool = False
    imap_host: str = ""
    imap_port: int = 993
    imap_security: Literal["ssl", "none"] = "ssl"     # "none" only for a local test server
    imap_username: str = ""
    imap_password: str = ""
    imap_folder: str = "INBOX"
    inbox_poll_minutes: int = Field(5, ge=1, le=60)
    inbox_first_days: int = Field(14, ge=1, le=90)    # the first check reads this many days back

    # Scheduled follow-ups (Phase 15.3) are asked for only on these days and hours (company time).
    follow_up_days: str = "sun,mon,tue,wed,thu"
    follow_up_hours: str = "9-18"

    # Push notifications with sound (Phase 11b): the server's VAPID key pair. Make them with
    # scripts\push-keys.ps1; the private key stays in .env. VAPID_SUBJECT: a mailto: or https: address the
    # push services can reach you at (empty = COMPANY_EMAIL, the SMTP account, or COMPANY_WEBSITE).
    vapid_public_key: str = ""
    vapid_private_key: SecretStr = SecretStr("")
    vapid_subject: str = ""

    # Website contact form (Phase 11.4): POST /api/v1/intake/website turns a message into a new lead.
    # Off while INTAKE_KEY is empty. The key sits in the website's HTML, so it is a site key, not a
    # password: the per-address and hourly limits, the hidden spam field and INTAKE_ORIGINS do the rest.
    intake_key: str = ""
    intake_origins: Annotated[list[str], NoDecode] = []   # websites whose browsers may send the form
    intake_per_address_per_hour: int = Field(5, ge=1, le=100)
    intake_per_hour: int = Field(30, ge=1, le=1000)       # all addresses together
    intake_public_url: str = ""   # empty = https://<APP_URL host>:8443/intake (the Tailscale Funnel default)

    # AI provider (Phase 6). The backend talks to it; the key never leaves the server.
    # freellmapi: FreeLLMAPI (OpenAI-compatible /v1, Bearer unified key). The Windows desktop app
    #   (Microsoft Store / .exe) listens on http://127.0.0.1:31415/v1; a server install
    #   (npm / Docker) on http://localhost:3001/v1.
    # openai_compatible: any other server with the same /v1/chat/completions API; set the address,
    #   key (if it needs one) and model yourself.
    # none: no provider configured; every AI call is refused with "ai_not_configured".
    ai_provider: Literal["none", "freellmapi", "openai_compatible"] = "none"
    ai_base_url: str = ""          # empty = the provider's usual address (see ai_base_url_effective)
    ai_api_key: SecretStr = SecretStr("")
    ai_model: str = ""             # empty = "auto" for FreeLLMAPI (its router picks)
    ai_timeout_seconds: int = Field(60, ge=5, le=300)
    ai_max_output_tokens: int = Field(4096, ge=16, le=16384)  # a structured report in Arabic needs room
    # Workflow engine (Phase 8): a thread inside the API checks schedules, approvals and retries.
    workflow_worker: bool = True
    workflow_poll_seconds: int = Field(15, ge=2, le=300)
    # Sales Researcher (Phase 9.3): how many pages of a lead's website to read. Local and private
    # network addresses are always refused; research_allow_private_hosts exists only for tests.
    research_max_pages: int = Field(4, ge=1, le=6)
    research_allow_private_hosts: bool = False

    # Finding new leads (Phase 13.1) in Overture Maps' open places data. Empty = the latest release, read from
    # Overture's public files; OVERTURE_PLACES_PATH points to local GeoParquet files instead (tests, offline copies).
    overture_release: str = ""
    overture_places_path: str = ""
    leads_data_dir: str = ""                     # where a city's places are kept after the first read; empty = data/overture
    leads_daily_import_limit: int = Field(200, ge=1, le=2000)   # new leads from all campaigns in one company day

    # Usage limits per company day; 0 = no limit.
    ai_daily_request_limit: int = Field(500, ge=0)
    ai_daily_token_limit: int = Field(500_000, ge=0)

    @field_validator("cors_origins", "intake_origins", mode="before")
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
    def smtp_sender(self) -> str:
        return (self.smtp_from_email or self.smtp_username).strip()

    @property
    def email_configured(self) -> bool:
        return bool(self.smtp_host.strip() and self.smtp_sender and "@" in self.smtp_sender)

    @field_validator("follow_up_days")
    @classmethod
    def _days(cls, v: str) -> str:
        days = [d.strip().lower()[:3] for d in v.split(",") if d.strip()]
        if not days or any(d not in WEEKDAYS for d in days):
            raise ValueError("FOLLOW_UP_DAYS: comma-separated days, e.g. sun,mon,tue,wed,thu")
        return ",".join(days)

    @field_validator("follow_up_hours")
    @classmethod
    def _hours(cls, v: str) -> str:
        m = re.fullmatch(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*", v)
        if not m or not 0 <= int(m.group(1)) < int(m.group(2)) <= 24:
            raise ValueError("FOLLOW_UP_HOURS: from-to in 24h hours, e.g. 9-18")
        return f"{int(m.group(1))}-{int(m.group(2))}"

    @property
    def follow_up_window(self) -> tuple[tuple[int, ...], int, int]:
        """(Python weekdays, first hour, end hour)."""
        a, b = self.follow_up_hours.split("-")
        return tuple(WEEKDAYS[d] for d in self.follow_up_days.split(",")), int(a), int(b)

    @property
    def imap_server(self) -> str:
        if self.imap_host.strip():
            return self.imap_host.strip()
        return "imap.gmail.com" if self.smtp_host.strip().lower() == "smtp.gmail.com" else ""

    @property
    def imap_user(self) -> str:
        return (self.imap_username or self.smtp_username).strip()

    @property
    def inbox_configured(self) -> bool:
        return bool(self.imap_server and self.imap_user and (self.imap_password or self.smtp_password))

    @property
    def company_tz(self) -> ZoneInfo:
        return ZoneInfo(self.company_timezone)

    @field_validator("session_cookie_secure", mode="before")
    @classmethod
    def _empty_is_auto(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("ai_base_url", "ai_model", "intake_key", "intake_public_url", "app_url", "vapid_public_key", "vapid_subject", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("ai_base_url")
    @classmethod
    def _http_url(cls, value: str) -> str:
        if value and not value.lower().startswith(("http://", "https://")):
            raise ValueError("AI_BASE_URL must start with http:// or https://")
        return value.rstrip("/")

    @property
    def ai_base_url_effective(self) -> str:
        if self.ai_base_url:
            return self.ai_base_url
        return "http://127.0.0.1:31415/v1" if self.ai_provider == "freellmapi" else ""

    @property
    def ai_model_effective(self) -> str:
        return self.ai_model or ("auto" if self.ai_provider == "freellmapi" else "")

    @property
    def cookie_secure(self) -> bool:
        """Secure cookies in production or when the system is opened over HTTPS (Tailscale); browsers
        still keep them on http://localhost."""
        if self.session_cookie_secure is not None:
            return self.session_cookie_secure
        return self.app_env == "production" or self.app_url.lower().startswith("https://")

    @property
    def app_origin(self) -> str | None:
        parsed = urlparse(self.app_url)
        return f"{parsed.scheme}://{parsed.netloc}".lower() if parsed.scheme in ("http", "https") and parsed.netloc else None

    @property
    def allowed_origins(self) -> list[str]:
        """CORS_ORIGINS plus the origin of APP_URL, so the address in APP_URL works without listing it twice."""
        origins = list(self.cors_origins)
        if self.app_origin and self.app_origin not in origins:
            origins.append(self.app_origin)
        return origins

    @property
    def push_configured(self) -> bool:
        return bool(self.vapid_public_key and self.vapid_private_key.get_secret_value())

    @property
    def vapid_contact(self) -> str:
        if self.vapid_subject:
            return self.vapid_subject
        email = self.company_email or self.smtp_from_email or self.smtp_username
        return f"mailto:{email}" if email else (self.company_website or "https://primebitweb.github.io")

    @property
    def intake_enabled(self) -> bool:
        return len(self.intake_key) >= 16

    @property
    def intake_url(self) -> str | None:
        """Where the website form sends to: INTAKE_PUBLIC_URL, or the Funnel address next to an https APP_URL."""
        if self.intake_public_url:
            return self.intake_public_url.rstrip("/") + "/website"
        parsed = urlparse(self.app_url)
        if parsed.scheme == "https" and parsed.hostname:
            return f"https://{parsed.hostname}:8443/intake/website"
        return None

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
