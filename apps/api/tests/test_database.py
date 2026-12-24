"""Phase 2 tests on a real PostgreSQL server.

Two throw-away databases are created next to the one in DATABASE_URL:
  <name>_test      migrated + seeded, used by most tests (each test rolls back)
  <name>_test_mig  used only for the downgrade / re-upgrade test
Both are dropped at the end. Tests are skipped (not passed) when PostgreSQL is unreachable.
"""

import os
import uuid

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import check_database, dispose_engines
from app.db.init import alembic_config, ensure_database, init_database
from app.db.seed import seed
from app.models import Agent, AuditLog, Base, Department, Notification, Role, User

BASE_URL = os.environ.get("DATABASE_URL", Settings().database_url)
EXPECTED_TABLES = {
    "alembic_version", "users", "roles", "permissions", "user_roles", "role_permissions",
    "departments", "agents", "audit_logs", "notifications",
}

pytestmark = pytest.mark.skipif(not check_database(BASE_URL, 3)[0], reason="PostgreSQL not reachable at DATABASE_URL")


def _url_for(suffix: str) -> str:
    u = make_url(BASE_URL)
    return u.set(database=f"{u.database}_{suffix}").render_as_string(hide_password=False)


def _drop(url: str) -> None:
    u = make_url(url)
    admin = create_engine(u.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{u.database}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="module")
def engine():
    url = _url_for("test")
    _drop(url)
    init_database(url, log=lambda *_: None)
    eng = create_engine(url)
    yield eng
    eng.dispose()
    dispose_engines()
    _drop(url)


@pytest.fixture
def db(engine):
    """A session whose changes are rolled back after the test."""
    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    trans.rollback()
    conn.close()


def expect_db_error(db: Session, exc_type, fn):
    """Run fn inside a savepoint and assert the database rejects it."""
    with pytest.raises(exc_type):
        with db.begin_nested():
            fn()
            db.flush()


# ---------- migration ----------

def test_migration_creates_expected_tables(engine):
    assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES


def test_models_match_migration(engine):
    """Autogenerate finds no difference: models.py and migration 0001 agree."""
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == []


def test_downgrade_and_upgrade_again():
    url = _url_for("test_mig")
    _drop(url)
    try:
        ensure_database(url)
        cfg = alembic_config(url)
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        eng = create_engine(url)
        assert set(inspect(eng).get_table_names()) == {"alembic_version"}
        with eng.connect() as c:
            assert c.scalar(text("SELECT count(*) FROM pg_proc WHERE proname IN ('set_updated_at','audit_logs_append_only')")) == 0
        command.upgrade(cfg, "head")
        assert set(inspect(eng).get_table_names()) == EXPECTED_TABLES
        eng.dispose()
    finally:
        _drop(url)


# ---------- seeds ----------

def test_seed_counts(db):
    assert db.scalar(select(text("count(*)")).select_from(Department)) == 7
    assert db.scalar(select(text("count(*)")).select_from(Agent)) == 5


def test_seed_is_idempotent(db):
    assert seed(db).total == 0


def test_seed_agents_departments_and_safe_defaults(db):
    rows = {a.key: a for a in db.scalars(select(Agent))}
    assert {k: a.department.key for k, a in rows.items()} == {
        "executive-assistant": "executive",
        "sales-researcher": "sales",
        "sales-manager": "sales",
        "project-manager": "operations",
        "wordpress-developer": "engineering",
    }
    for a in rows.values():
        assert a.status == "draft"
        assert a.model_provider is None and a.model_name is None  # no invented models
        assert a.tools == [] and a.permissions == []
        assert "Never claim that you executed code" in a.system_instructions
        assert "CEO approval is required" in a.system_instructions
        assert len(a.responsibilities) >= 5


def test_roles_and_permissions(db):
    roles = {r.key: r for r in db.scalars(select(Role))}
    assert len(roles["ceo"].permissions) == 12
    assert {p.key for p in roles["viewer"].permissions} == {
        "users.read", "departments.read", "agents.read", "notifications.read",
    }


# ---------- insert / retrieve / relationships ----------

def make_user(db, email="ceo@primebitweb.test") -> User:
    u = User(email=email, full_name="Test CEO")
    db.add(u)
    db.flush()
    return u


def test_insert_and_retrieve_user_with_role(db):
    u = make_user(db)
    u.roles.append(db.scalar(select(Role).where(Role.key == "ceo")))
    db.flush()
    db.expire_all()
    got = db.scalar(select(User).where(User.email == "ceo@primebitweb.test"))
    assert isinstance(got.id, uuid.UUID)
    assert got.preferred_language == "ar" and got.is_active is True
    assert [r.key for r in got.roles] == ["ceo"]
    assert got.created_at.tzinfo is not None


def test_updated_at_trigger(db):
    d = db.scalar(select(Department).where(Department.key == "marketing"))
    before = d.updated_at
    db.execute(text("SELECT pg_sleep(0.01)"))
    db.execute(text("UPDATE departments SET description = 'changed' WHERE key = 'marketing'"))  # raw SQL, no ORM onupdate
    db.expire_all()
    assert db.scalar(select(Department.updated_at).where(Department.key == "marketing")) > before


# ---------- constraints ----------

def test_duplicate_email_rejected(db):
    make_user(db, "a@x.test")
    expect_db_error(db, IntegrityError, lambda: db.add(User(email="a@x.test", full_name="Other")))


@pytest.mark.parametrize("email", ["Upper@x.test", "no-at-sign", "@x.test"])
def test_invalid_email_rejected(db, email):
    expect_db_error(db, IntegrityError, lambda: db.add(User(email=email, full_name="X")))


def test_invalid_agent_values_rejected(db):
    dept = db.scalar(select(Department).where(Department.key == "marketing"))
    base = dict(name="X", job_title="Y", department_id=dept.id, avatar_initials="XY")
    expect_db_error(db, IntegrityError, lambda: db.add(Agent(key="ok-key", status="working", **base)))
    expect_db_error(db, IntegrityError, lambda: db.add(Agent(key="Bad Key", **base)))
    # 4 letters: rejected by the column length (DataError) before the check constraint
    expect_db_error(db, DBAPIError, lambda: db.add(Agent(key="ok-key2", **{**base, "avatar_initials": "ABCD"})))
    expect_db_error(db, IntegrityError, lambda: db.add(Agent(key="ok-key5", **{**base, "avatar_initials": ""})))
    expect_db_error(db, IntegrityError, lambda: db.add(Agent(key="ok-key3", responsibilities={"a": 1}, **base)))
    expect_db_error(db, IntegrityError, lambda: db.add(Agent(key="ok-key4", **{**base, "department_id": uuid.uuid4()})))


def test_invalid_notification_severity_rejected(db):
    u = make_user(db)
    expect_db_error(db, IntegrityError, lambda: db.add(Notification(user_id=u.id, type="t", title="T", severity="urgent")))


# ---------- safe deletion ----------

def test_department_with_agents_cannot_be_deleted(db):
    expect_db_error(db, IntegrityError, lambda: db.execute(text("DELETE FROM departments WHERE key = 'sales'")))


def test_deleting_user_cascades_and_keeps_audit_history(db):
    u = make_user(db)
    u.roles.append(db.scalar(select(Role).where(Role.key == "viewer")))
    db.add(Notification(user_id=u.id, type="welcome", title="Welcome"))
    db.add(AuditLog(actor_type="user", actor_user_id=u.id, actor_label="Test CEO", action="user.login"))
    db.flush()
    uid = u.id
    db.execute(text("DELETE FROM users WHERE id = :id"), {"id": uid})
    assert db.scalar(text("SELECT count(*) FROM user_roles WHERE user_id = :id"), {"id": uid}) == 0
    assert db.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :id"), {"id": uid}) == 0
    row = db.execute(text("SELECT actor_user_id, actor_label FROM audit_logs WHERE action = 'user.login'")).one()
    assert row.actor_user_id is None and row.actor_label == "Test CEO"


# ---------- audit log is append-only ----------

@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_logs SET action = 'tampered'",
        "UPDATE audit_logs SET details = '{\"x\": 1}'::jsonb",
        "DELETE FROM audit_logs",
        "TRUNCATE audit_logs",
    ],
)
def test_audit_log_cannot_be_changed(db, sql):
    assert db.scalar(text("SELECT count(*) FROM audit_logs")) >= 1  # the seed entry
    expect_db_error(db, DBAPIError, lambda: db.execute(text(sql)))


# ---------- API ----------

def test_overview_endpoint_reports_schema_and_counts(engine):
    from fastapi.testclient import TestClient

    from app.main import create_app

    url = engine.url.render_as_string(hide_password=False)
    r = TestClient(create_app(Settings(app_env="test", database_url=url))).get("/api/v1/system/overview")
    body = r.json()
    assert r.status_code == 200
    assert body["schema_revision"] == "0001" and body["schema_up_to_date"] is True
    assert body["counts"]["departments"] == 7 and body["counts"]["agents"] == 5


def test_overview_on_empty_database_says_not_migrated():
    from fastapi.testclient import TestClient

    from app.main import create_app

    url = _url_for("test_empty")
    _drop(url)
    try:
        ensure_database(url)
        r = TestClient(create_app(Settings(app_env="test", database_url=url))).get("/api/v1/system/overview")
        assert r.status_code == 200
        assert r.json()["schema_revision"] is None and r.json()["schema_up_to_date"] is False
    finally:
        dispose_engines()
        _drop(url)
