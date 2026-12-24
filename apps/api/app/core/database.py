"""Database connection configuration.

Phase 1 only prepares the connection and a health check. Tables, models and
migrations arrive in Phase 2. The API starts even when PostgreSQL is down;
/api/v1/health then reports the database as unavailable.
"""

import logging
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("app.database")


@lru_cache
def get_engine(url: str, connect_timeout: int = 3) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": connect_timeout},
    )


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
