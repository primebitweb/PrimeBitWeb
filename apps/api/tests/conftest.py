"""Shared test helpers.

Database tests run against real PostgreSQL in throw-away databases named after the one
in DATABASE_URL (e.g. primebitweb_test). They are skipped, not passed, when PostgreSQL
is unreachable.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

# The developer's own .env may hold a real AI provider and key (Phase 6). Environment variables
# win over .env, so pin every AI setting to "not configured": no test depends on, or calls, a real
# provider. Tests that need a provider pass their own values (see tests/test_ai.py).
os.environ.update({
    "AI_PROVIDER": "none", "AI_BASE_URL": "", "AI_API_KEY": "", "AI_MODEL": "", "AI_TIMEOUT_SECONDS": "60",
    "AI_MAX_OUTPUT_TOKENS": "4096", "AI_DAILY_REQUEST_LIMIT": "500", "AI_DAILY_TOKEN_LIMIT": "500000",
    # Tests drive the workflow worker themselves (tick()); no background thread.
    "WORKFLOW_WORKER": "false",
})

from app.core.config import Settings  # noqa: E402
from app.core.database import check_database, dispose_engines  # noqa: E402
from app.db.init import init_database  # noqa: E402

BASE_URL = os.environ.get("DATABASE_URL", Settings().database_url)
DB_AVAILABLE = check_database(BASE_URL, 3)[0]
needs_db = pytest.mark.skipif(not DB_AVAILABLE, reason="PostgreSQL not reachable at DATABASE_URL")


def url_for(suffix: str) -> str:
    u = make_url(BASE_URL)
    return u.set(database=f"{u.database}_{suffix}").render_as_string(hide_password=False)


def drop_database(url: str) -> None:
    dispose_engines()
    u = make_url(url)
    admin = create_engine(u.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{u.database}" WITH (FORCE)'))
    admin.dispose()


@contextmanager
def temp_database(suffix: str, seed: bool = True) -> Iterator[str]:
    """A freshly created, migrated (and seeded) database; dropped afterwards."""
    url = url_for(suffix)
    drop_database(url)
    init_database(url, run_seed=seed, log=lambda *_: None)
    try:
        yield url
    finally:
        drop_database(url)


@pytest.fixture(autouse=True)
def _close_pooled_connections():
    """No test leaves database connections open for the next one."""
    yield
    dispose_engines()
