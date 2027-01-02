"""Phase 2 tests on a real PostgreSQL server.

Two throw-away databases are created next to the one in DATABASE_URL:
  <name>_test      migrated + seeded, used by most tests (each test rolls back)
  <name>_test_mig  used only for the downgrade / re-upgrade test
Both are dropped at the end. Tests are skipped (not passed) when PostgreSQL is unreachable.
"""

import uuid

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.init import alembic_config, ensure_database
from app.db.seed import seed
from app.models import Agent, AuditLog, Base, Department, Notification, Role, User
from tests.conftest import drop_database, needs_db, temp_database, url_for

EXPECTED_TABLES = {
    "alembic_version", "users", "roles", "permissions", "user_roles", "role_permissions",
    "departments", "agents", "audit_logs", "notifications", "sessions", "clients", "leads", "lead_activities", "projects", "project_milestones", "tasks", "approval_requests", "system_controls", "ai_runs", "agent_tasks", "agent_memory",
    "workflows", "workflow_runs", "workflow_run_steps",
    "services", "service_prices", "quotations", "quotation_items", "invoices", "invoice_items", "payments", "email_messages",
    "push_subscriptions", "lead_findings", "do_not_contact", "task_outputs", "task_stages", "lead_campaigns", "outbound_messages", "inbound_emails",
}

pytestmark = needs_db


@pytest.fixture(scope="module")
def engine():
    with temp_database("test") as url:
        eng = create_engine(url)
        yield eng
        eng.dispose()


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
    """db-init = Alembic migrations + LangGraph's own checkpoint tables (Phase 8)."""
    from app.db.alembic_filter import LANGGRAPH_TABLES

    assert set(inspect(engine).get_table_names()) == EXPECTED_TABLES | LANGGRAPH_TABLES


def test_models_match_migration(engine):
    """Autogenerate finds no difference: models.py and migration 0001 agree."""
    with engine.connect() as conn:
        from app.db.alembic_filter import include_object  # same filter Alembic uses: LangGraph's own tables are not ours

        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True, "include_object": include_object}), Base.metadata)
    assert diff == []


def test_downgrade_and_upgrade_again():
    url = url_for("test_mig")
    drop_database(url)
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
        drop_database(url)


# ---------- seeds ----------

def test_seed_counts(db):
    assert db.scalar(select(text("count(*)")).select_from(Department)) == 7
    assert db.scalar(select(text("count(*)")).select_from(Agent)) == 8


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
        "marketing-specialist": "marketing",           # Phase 12.5
        "support-specialist": "support",
        "finance-admin": "finance-hr-admin",
    }
    for a in rows.values():
        assert a.status == "draft"
        assert a.model_provider is None and a.model_name is None  # no invented models
        if a.key == "executive-assistant":  # employees with a runtime get read tools only
            assert a.tools == ["tasks.overview", "projects.overview", "leads.overview", "approvals.overview", "clients.overview", "activity.recent"]
            assert a.permissions == ["company.read", "audit.read", "drafts.create"]  # nothing external
            assert a.memory_config == {"enabled": True, "recent_reports": 3}
        elif a.key == "wordpress-developer":  # Phase 9.4: reads projects and the client's public site; no website.modify
            assert a.tools == ["projects.overview", "project.detail", "site.audit"]
            assert a.permissions == ["company.read", "drafts.create", "research.public"]
            assert a.memory_config == {"enabled": True, "recent_reports": 3}
        elif a.key == "sales-researcher":  # Phase 9.3: reads leads and the lead's public website; never contacts anyone
            assert a.tools == ["leads.pipeline", "lead.detail", "website.check"]
            assert a.permissions == ["company.read", "drafts.create", "research.public"]
            assert a.memory_config == {"enabled": True, "recent_reports": 3}
        elif a.key == "sales-manager":  # Phase 9.2: pipeline and lead tools; no external permission (drafts only)
            assert a.tools == ["leads.overview", "leads.pipeline", "lead.detail", "services.catalog"]  # 10.1: price list
            assert a.permissions == ["company.read", "drafts.create"]
            assert a.memory_config == {"enabled": True, "recent_reports": 3}
        elif a.key == "project-manager":  # Phase 9: read tools for projects and the team; nothing external
            assert a.tools == ["projects.overview", "tasks.overview", "project.detail", "team.workload"]
            assert a.permissions == ["company.read", "drafts.create"]
            assert a.memory_config == {"enabled": True, "recent_reports": 3}
        elif a.key == "finance-admin":  # Phase 12.5: reads invoices, quotations and payments; never pays or sends
            assert a.tools == ["finance.overview"] and a.permissions == ["company.read", "finance.read", "drafts.create"]
        else:  # Phase 12.5: marketing and support read company data; publishing / contacting would need approval
            assert a.key in ("marketing-specialist", "support-specialist") and a.permissions == ["company.read", "drafts.create"]
        assert "Never claim that you executed code" in a.system_instructions
        assert "CEO approval is required" in a.system_instructions
        assert len(a.responsibilities) >= 5


def test_roles_and_permissions(db):
    roles = {r.key: r for r in db.scalars(select(Role))}
    assert len(roles["ceo"].permissions) == 33
    assert {p.key for p in roles["viewer"].permissions} == {
        "users.read", "departments.read", "agents.read", "clients.read", "leads.read", "projects.read", "tasks.read", "approvals.read", "workflows.read", "services.read", "quotations.read", "invoices.read", "finance.reports", "notifications.read",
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


def test_upgrade_existing_phase2_database_keeps_data():
    """The CEO's database is at 0001 with Phase 2 data; db-init must upgrade it without losing anything."""
    from app.db.init import head_revision, init_database

    url = url_for("test_upgrade")
    drop_database(url)
    try:
        ensure_database(url)
        cfg = alembic_config(url)
        command.upgrade(cfg, "0001")
        eng = create_engine(url)
        with Session(eng) as s, s.begin():
            seed(s)
            # raw SQL: the 0001 schema has no lockout columns yet
            s.execute(text("INSERT INTO users (email, full_name) VALUES ('old@primebitweb.com', 'Phase Two User')"))
        init_database(url, log=lambda *_: None)  # what db-init.ps1 runs
        with eng.connect() as c:  # noqa: SIM117
            assert c.scalar(text("SELECT version_num FROM alembic_version")) == head_revision()
            assert c.scalar(text("SELECT count(*) FROM departments")) == 7
            assert c.scalar(text("SELECT count(*) FROM agents")) == 8
            row = c.execute(text("SELECT failed_login_attempts, locked_until FROM users WHERE email = 'old@primebitweb.com'")).one()
            assert row.failed_login_attempts == 0 and row.locked_until is None
        eng.dispose()
    finally:
        drop_database(url)


def test_whatsapp_message_rules(db):
    """Phase 15.1: an email needs an address, a WhatsApp message a phone; only WhatsApp messages wait as "ready"."""
    from app.models import Lead, OutboundMessage

    lead = Lead(name="WA rules")
    db.add(lead)
    db.flush()
    base = {"kind": "outreach", "lead_id": lead.id}
    expect_db_error(db, IntegrityError, lambda: db.add(OutboundMessage(channel="whatsapp", **base)))
    expect_db_error(db, IntegrityError, lambda: db.add(OutboundMessage(channel="email", to_phone="+201001234567", **base)))
    expect_db_error(db, IntegrityError, lambda: db.add(OutboundMessage(channel="sms", to_phone="+201001234567", **base)))
    expect_db_error(db, IntegrityError, lambda: db.add(OutboundMessage(channel="email", to_email="a@b.example", status="ready", **base)))
    lead = Lead(name="WA rules 2")
    db.add(lead)
    db.flush()
    db.add(OutboundMessage(channel="whatsapp", to_phone="+201001234567", status="ready", kind="outreach", lead_id=lead.id))
    db.flush()
