"""Database connection configuration.

Phase 1 only prepares the connection and a health check. Tables, models and
migrations arrive in Phase 2. The API starts even when PostgreSQL is down;
/api/v1/health then reports the database as unavailable.
"""

import logging
import threading

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("app.database")


_engines: dict[tuple[str, int], Engine] = {}
_lock = threading.Lock()


def get_engine(url: str, connect_timeout: int = 3) -> Engine:
    """One pooled engine per (url, timeout), created on first use."""
    key = (url, connect_timeout)
    with _lock:
        engine = _engines.get(key)
        if engine is None:
            engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": connect_timeout})
            _engines[key] = engine
        return engine


def dispose_engines() -> None:
    """Close every pooled connection (app shutdown, tests)."""
    with _lock:
        for engine in _engines.values():
            engine.dispose()
        _engines.clear()


def get_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def check_database(url: str, connect_timeout: int = 3) -> tuple[bool, str | None]:
    """Run SELECT 1. Returns (ok, error_type). Never returns the URL or password.

    A malformed DATABASE_URL is reported like an unreachable database instead of crashing.
    """
    try:
        engine = get_engine(url, connect_timeout)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:
        logger.warning("Database check failed: %s", type(exc).__name__)
        return False, type(exc).__name__
