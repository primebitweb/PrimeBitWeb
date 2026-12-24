import pytest

from app.core.database import dispose_engines


@pytest.fixture(autouse=True)
def _close_pooled_connections():
    """No test leaves database connections open for the next one."""
    yield
    dispose_engines()
