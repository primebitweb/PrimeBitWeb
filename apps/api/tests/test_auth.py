"""Phase 3 tests: sign-in, sessions, lockout, permissions, CSRF origin check, audit entries."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.orm import Session

from app.cli import CliError, create_user, set_password
from app.core.config import Settings
from app.core.deps import utcnow
from app.main import create_app
from app.models import AuditLog, User, UserSession
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture(scope="module")
def url():
    with temp_database("test_auth") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


@pytest.fixture
def db(url):
    eng = create_engine(url)
    with Session(eng) as s:
        yield s
    eng.dispose()


@pytest.fixture
def client(url):
    return TestClient(create_app(Settings(app_env="test", database_url=url, login_max_attempts=3, login_lock_minutes=15)))


def login(client, email, password, headers=ORIGIN):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password}, headers=headers)


def last_audit(db, action):
    db.expire_all()
    return db.scalar(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()))


def reset_user(db, email):
    db.execute(update(User).where(User.email == email).values(failed_login_attempts=0, locked_until=None, is_active=True))
    db.commit()


# ---------- sign in ----------

def test_login_success_sets_secure_cookie_and_returns_permissions(client, db):
    r = login(client, CEO[0].upper(), CEO[1])  # email is case-insensitive
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["email"] == CEO[0] and body["roles"] == ["ceo"]
    assert "audit.read" in body["permissions"] and len(body["permissions"]) == 32
    cookie = r.headers["set-cookie"].lower()
    assert "pbw_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie and "max-age=43200" in cookie
    assert "secure" not in cookie  # development over http://localhost
    entry = last_audit(db, "auth.login")
    assert entry.actor_label == CEO[0] and entry.request_id  # ip_address: see test_client_ip_recorded


def test_session_token_is_stored_hashed(client, db):
    r = login(client, *CEO)
    token = r.cookies["pbw_session"]
    db.expire_all()
    hashes = set(db.scalars(select(UserSession.token_hash)))
    assert token not in hashes and all(len(h) == 64 for h in hashes)


def test_password_is_stored_as_argon2_hash(db):
    h = db.scalar(select(User.password_hash).where(User.email == CEO[0]))
    assert h.startswith("$argon2id$") and CEO[1] not in h


def test_wrong_password_and_unknown_email_get_the_same_answer(client, db):
    a = login(client, CEO[0], "wrong-password-123")
    b = login(client, "nobody@primebitweb.com", "wrong-password-123")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json() == {"detail": {"code": "invalid_credentials", "message": "Invalid email or password"}}
    assert "set-cookie" not in a.headers
    assert last_audit(db, "auth.login_failed").details == {"reason": "unknown_email"}
    reset_user(db, CEO[0])


def test_inactive_user_cannot_sign_in(client, db):
    db.execute(update(User).where(User.email == VIEWER[0]).values(is_active=False))
    db.commit()
    try:
        assert login(client, *VIEWER).status_code == 401
        assert last_audit(db, "auth.login_failed").details == {"reason": "account_inactive"}
    finally:
        reset_user(db, VIEWER[0])


def test_invalid_input_rejected(client):
    assert client.post("/api/v1/auth/login", json={"email": "not-an-email", "password": "x"}, headers=ORIGIN).status_code == 422
    assert client.post("/api/v1/auth/login", json={"email": CEO[0]}, headers=ORIGIN).status_code == 422


def test_lockout_after_too_many_failures(client, db):
    for _ in range(3):  # login_max_attempts=3 in this client
        assert login(client, VIEWER[0], "wrong-password-123").status_code == 401
    r = login(client, *VIEWER)  # correct password, but locked
    assert r.status_code == 429 and r.json()["detail"]["code"] == "account_locked"
    assert last_audit(db, "auth.account_locked") is not None
    # lock expires
    db.execute(update(User).where(User.email == VIEWER[0]).values(locked_until=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert login(client, *VIEWER).status_code == 200
    db.expire_all()
    assert db.scalar(select(User.failed_login_attempts).where(User.email == VIEWER[0])) == 0


# ---------- protected routes and permissions ----------

def test_protected_routes_require_sign_in(client):
    for path in ("/api/v1/auth/me", "/api/v1/system/overview", "/api/v1/audit-logs"):
        r = client.get(path)
        assert r.status_code == 401 and r.json()["detail"]["code"] == "not_authenticated", path
    assert client.get("/api/v1/health").status_code == 200  # public


def test_signed_in_user_can_use_protected_routes(client):
    login(client, *CEO)
    assert client.get("/api/v1/auth/me").json()["email"] == CEO[0]
    ov = client.get("/api/v1/system/overview").json()
    assert ov["schema_revision"] == ov["schema_head"] and ov["schema_up_to_date"] is True
    assert ov["counts"]["users"] == 2 and ov["counts"]["agents"] == 5


def test_viewer_is_denied_audit_log_and_denial_is_audited(client, db):
    login(client, *VIEWER)
    r = client.get("/api/v1/audit-logs")
    assert r.status_code == 403
    assert r.json()["detail"] == {"code": "permission_denied", "message": "You do not have permission", "permission": "audit.read"}
    e = last_audit(db, "auth.permission_denied")
    assert e.actor_label == VIEWER[0] and e.details["permission"] == "audit.read"


def test_ceo_reads_audit_log_with_paging(client):
    login(client, *CEO)
    first = client.get("/api/v1/audit-logs", params={"limit": 2}).json()
    assert len(first["items"]) == 2 and first["next_cursor"]
    second = client.get("/api/v1/audit-logs", params={"limit": 2, "cursor": first["next_cursor"]}).json()
    assert {i["id"] for i in first["items"]}.isdisjoint({i["id"] for i in second["items"]})
    only_auth = client.get("/api/v1/audit-logs", params={"action": "auth."}).json()["items"]
    assert only_auth and all(i["action"].startswith("auth.") for i in only_auth)
    assert client.get("/api/v1/audit-logs", params={"cursor": "garbage"}).status_code == 422


# ---------- sessions ----------

def test_logout_revokes_session(client, db):
    login(client, *CEO)
    token = client.cookies.get("pbw_session")
    assert client.post("/api/v1/auth/logout", headers=ORIGIN).status_code == 204
    assert last_audit(db, "auth.logout").actor_label == CEO[0]
    client.cookies.set("pbw_session", token)  # replay the old cookie
    assert client.get("/api/v1/auth/me").json()["detail"]["code"] == "session_invalid"


def test_expired_session_rejected(client, db):
    login(client, *CEO)
    db.execute(text("UPDATE sessions SET created_at = now() - interval '2 days', expires_at = now() - interval '1 second'"))
    db.commit()
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "session_expired"


def test_forged_token_rejected(client):
    client.cookies.set("pbw_session", "forged-token-value")
    assert client.get("/api/v1/auth/me").json()["detail"]["code"] == "session_invalid"


def test_deactivating_user_ends_access(client, db):
    login(client, *VIEWER)
    db.execute(update(User).where(User.email == VIEWER[0]).values(is_active=False))
    db.commit()
    try:
        assert client.get("/api/v1/auth/me").json()["detail"]["code"] == "account_inactive"
    finally:
        reset_user(db, VIEWER[0])


def test_cookie_is_secure_in_production(url):
    c = TestClient(create_app(Settings(app_env="production", database_url=url)), base_url="https://testserver")
    r = login(c, *CEO)
    assert "secure" in r.headers["set-cookie"].lower()


# ---------- CSRF ----------

def test_state_changing_request_from_foreign_origin_blocked(client):
    r = login(client, *CEO, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "origin_not_allowed"
    assert "set-cookie" not in r.headers


# ---------- account CLI ----------

def test_cli_password_policy_and_duplicates(db):
    with pytest.raises(CliError, match="at least 12"):
        create_user(db, "new@primebitweb.com", "New Person", "short", ["viewer"])
    with pytest.raises(CliError, match="email name"):
        create_user(db, "mahmoud@primebitweb.com", "M", "mahmoud-2026-secure", ["viewer"])
    with pytest.raises(CliError, match="already exists"):
        create_user(db, CEO[0], "Again", "Yet-Another-Pass-77", ["ceo"])
    with pytest.raises(CliError, match="Unknown role"):
        create_user(db, "x@primebitweb.com", "X", "Yet-Another-Pass-77", ["superuser"])
    db.rollback()


def test_cli_set_password_unlocks_and_signs_out(client, db):
    login(client, *VIEWER)
    db.execute(update(User).where(User.email == VIEWER[0]).values(locked_until=utcnow() + timedelta(minutes=10)))
    db.commit()
    set_password(db, VIEWER[0], "Brand-New-Password-55")
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401  # old session revoked
    assert login(client, VIEWER[0], "Brand-New-Password-55").status_code == 200
    set_password(db, VIEWER[0], VIEWER[1])
    db.commit()


def test_client_ip_recorded_and_invalid_ip_ignored(url, db):
    real = TestClient(create_app(Settings(app_env="test", database_url=url)), client=("203.0.113.7", 50000))
    assert login(real, *CEO).status_code == 200
    assert str(last_audit(db, "auth.login").ip_address) == "203.0.113.7"
    fake = TestClient(create_app(Settings(app_env="test", database_url=url)))  # host "testclient"
    assert login(fake, *CEO).status_code == 200
    assert last_audit(db, "auth.login").ip_address is None
