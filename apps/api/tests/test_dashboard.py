"""Phase 4 tests: dashboard summary (real data, permission-based blocks), profile update, password change."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import Agent, AuditLog, Notification, User
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture(scope="module")
def url():
    with temp_database("test_dash") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            ceo = create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.add(Notification(user_id=ceo.id, type="welcome", title="Welcome"))
            db.add(Notification(user_id=ceo.id, type="info", title="Read already", read_at=None))
            db.commit()
            db.execute(update(Notification).where(Notification.title == "Read already").values(read_at=Notification.created_at))
            db.commit()
        eng.dispose()
        yield u


@pytest.fixture
def db(url):
    eng = create_engine(url)
    with Session(eng) as s:
        yield s
    eng.dispose()


def client_for(url, who=None):
    c = TestClient(create_app(Settings(app_env="test", database_url=url)))
    if who:
        assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


# ---------- dashboard ----------

def test_dashboard_requires_sign_in(url):
    assert client_for(url).get("/api/v1/dashboard/summary").status_code == 401


def test_ceo_dashboard_has_real_numbers(url, db):
    c = client_for(url, CEO)
    c.post("/api/v1/auth/login", json={"email": CEO[0], "password": "wrong-password-9"}, headers=ORIGIN)
    d = c.get("/api/v1/dashboard/summary").json()
    assert d["unread_notifications"] == 1
    assert [x["key"] for x in d["departments"]][:2] == ["executive", "sales"]
    assert {x["key"]: x["agent_count"] for x in d["departments"]}["sales"] == 2
    assert sum(x["agent_count"] for x in d["departments"]) == 8
    assert d["agents"]["total"] == 8 and d["agents"]["by_status"] == {"draft": 8}
    assert all(a["model_configured"] is False for a in d["agents"]["items"])
    assert d["users"] == {"total": 2, "active": 2}
    sec = d["security"]
    assert sec["sign_ins"] >= 1 and sec["failed_sign_ins"] >= 1 and sec["active_sessions"] >= 1 and sec["locked_accounts_now"] == 0
    assert 1 <= len(d["recent_activity"]) <= 8
    assert d["recent_activity"][0]["action"].startswith("auth.")


def test_viewer_dashboard_hides_security_blocks(url):
    d = client_for(url, VIEWER).get("/api/v1/dashboard/summary").json()
    assert d["departments"] is not None and d["agents"] is not None and d["users"] is not None
    assert d["security"] is None and d["recent_activity"] is None


def test_dashboard_reflects_database_changes(url, db):
    c = client_for(url, CEO)
    db.execute(update(Agent).where(Agent.key == "project-manager").values(status="paused"))
    db.commit()
    try:
        assert c.get("/api/v1/dashboard/summary").json()["agents"]["by_status"] == {"draft": 7, "paused": 1}
    finally:
        db.execute(update(Agent).where(Agent.key == "project-manager").values(status="draft"))
        db.commit()


# ---------- profile ----------

def test_update_profile_language_and_name(url, db):
    c = client_for(url, VIEWER)
    r = c.patch("/api/v1/auth/me", json={"preferred_language": "en", "full_name": "  Sara V.  "}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["preferred_language"] == "en" and r.json()["full_name"] == "Sara V."
    db.expire_all()
    e = db.scalar(select(AuditLog).where(AuditLog.action == "user.profile_updated").order_by(AuditLog.occurred_at.desc()))
    assert e.details["changes"]["preferred_language"] == ["ar", "en"]
    assert c.patch("/api/v1/auth/me", json={"preferred_language": "fr"}, headers=ORIGIN).status_code == 422
    assert c.patch("/api/v1/auth/me", json={"full_name": ""}, headers=ORIGIN).status_code == 422
    assert client_for(url).patch("/api/v1/auth/me", json={"preferred_language": "ar"}, headers=ORIGIN).status_code == 401


# ---------- password change ----------

def test_change_password_flow(url, db):
    a = client_for(url, CEO)  # this browser changes the password
    b = client_for(url, CEO)  # another signed-in browser
    r = a.post("/api/v1/auth/change-password", json={"current_password": "nope-nope-nope", "new_password": "Whatever-New-Pass-1"}, headers=ORIGIN)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "wrong_current_password"
    r = a.post("/api/v1/auth/change-password", json={"current_password": CEO[1], "new_password": "short"}, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "weak_password"
    r = a.post("/api/v1/auth/change-password", json={"current_password": CEO[1], "new_password": CEO[1]}, headers=ORIGIN)
    assert r.status_code == 422 and "different" in r.json()["detail"]["message"]
    r = a.post("/api/v1/auth/change-password", json={"current_password": CEO[1], "new_password": "Fresh-Strong-Pass-77"}, headers=ORIGIN)
    assert r.status_code == 204
    assert a.get("/api/v1/auth/me").status_code == 200  # this session stays signed in
    assert b.get("/api/v1/auth/me").status_code == 401  # other sessions signed out
    assert client_for(url).post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers=ORIGIN).status_code == 401
    assert client_for(url).post("/api/v1/auth/login", json={"email": CEO[0], "password": "Fresh-Strong-Pass-77"}, headers=ORIGIN).status_code == 200
    db.expire_all()
    actions = set(db.scalars(select(AuditLog.action).where(AuditLog.actor_label == CEO[0])))
    assert {"user.password_changed", "user.password_change_failed"} <= actions
    # restore
    assert a.post("/api/v1/auth/change-password", json={"current_password": "Fresh-Strong-Pass-77", "new_password": CEO[1]}, headers=ORIGIN).status_code == 204
    assert db.scalar(select(User.password_hash).where(User.email == CEO[0])).startswith("$argon2id$")
