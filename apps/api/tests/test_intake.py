"""Phase 11.4: outside access (one address, Funnel guard, real visitor IP) and the website form that creates leads."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.cli import create_user
from app.core.audit import client_ip
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, Lead, LeadActivity, Notification
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
KEY = "k" * 24
SITE = "https://primebitweb.github.io"
FORM = "/api/v1/intake/website"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_intake") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Ahmed Nabil", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


@pytest.fixture
def db(url):
    eng = create_engine(url)
    with Session(eng) as s:
        for m in (Notification, LeadActivity, Lead):
            s.execute(delete(m))
        s.commit()
        yield s
    eng.dispose()


def app_client(url, peer=("testclient", 50000), **kw):
    v = dict(app_env="test", database_url=url, workflow_worker=False, intake_key=KEY, intake_origins=[SITE],
             app_url="https://pc.tail1234.ts.net")
    v.update(kw)
    return TestClient(create_app(Settings(**v)), client=peer)


def post(c, origin=SITE, **fields):
    data = {"key": KEY, "name": "Mona Adel", "email": "mona@shop.example", "message": "عاوزة متجر ووكومرس"} | fields
    return c.post(FORM, data=data, headers={"Origin": origin} if origin else {})


def test_settings_for_outside_access():
    s = Settings(app_url="https://pc.tail1234.ts.net/", cors_origins="http://localhost:3000")
    assert s.cookie_secure and s.app_origin == "https://pc.tail1234.ts.net"
    assert s.allowed_origins == ["http://localhost:3000", "https://pc.tail1234.ts.net"]
    assert s.intake_url == "https://pc.tail1234.ts.net:8443/intake/website"
    assert not Settings(app_url="http://localhost:3000").cookie_secure
    assert Settings(app_url="http://localhost:3000").intake_url is None
    assert Settings(intake_public_url="https://forms.example.com/intake/").intake_url == "https://forms.example.com/intake/website"
    assert not Settings(intake_key="short").intake_enabled and Settings(intake_key=KEY).intake_enabled


def _request(peer: str, xff: str | None) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "client": (peer, 1), "headers": headers})


def test_visitor_ip_behind_local_proxies():
    assert client_ip(_request("127.0.0.1", "100.64.0.7, 127.0.0.1")) == "100.64.0.7"   # phone -> Tailscale -> web app -> API
    assert client_ip(_request("127.0.0.1", "203.0.113.9")) == "203.0.113.9"           # Funnel -> API
    assert client_ip(_request("127.0.0.1", "127.0.0.1")) == "127.0.0.1"               # this PC
    assert client_ip(_request("198.51.100.4", "1.2.3.4")) == "198.51.100.4"           # not from this PC: header ignored
    assert client_ip(_request("127.0.0.1", "garbage, 127.0.0.1")) == "127.0.0.1"


def test_funnel_requests_reach_only_the_form(url, db):
    c = app_client(url)
    funnel = {"Tailscale-Funnel-Request": "?1"}
    r = c.get("/api/v1/auth/me", headers=funnel)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "public_access_blocked"
    assert c.get("/api/v1/online/status", headers=funnel).status_code == 403
    assert c.get("/api/v1/intake/ping", headers=funnel).json() == {"ok": True, "enabled": True}
    assert c.get("/api/v1/health", headers=funnel).status_code == 200
    # The app's own https address is a trusted browser origin without listing it in CORS_ORIGINS.
    r = c.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers={"Origin": "https://pc.tail1234.ts.net"})
    assert r.status_code == 200 and "secure" in r.headers["set-cookie"].lower()
    assert c.post("/api/v1/auth/logout", headers={"Origin": "https://evil.example"}).status_code == 403


def test_form_off_wrong_key_and_foreign_site(url, db):
    assert post(app_client(url, intake_key="")).json()["detail"]["code"] == "intake_disabled"
    c = app_client(url)
    r = post(c, key="wrong-key-wrong-key")
    assert r.status_code == 401 and r.headers["access-control-allow-origin"] == SITE
    r = post(c, origin="https://evil.example")
    assert r.status_code == 403 and "access-control-allow-origin" not in r.headers
    assert post(c, name="").json()["detail"]["code"] == "name_required"
    assert post(c, email="", phone="").json()["detail"]["code"] == "contact_required"
    assert post(c, email="not-an-email").json()["detail"]["field"] == "email"
    assert post(c, message="x" * 4001).json()["detail"]["code"] == "too_long"
    assert c.post(FORM, content=b"x" * 20_000, headers={"Content-Type": "text/plain"}).status_code == 413
    assert db.scalar(select(func.count()).select_from(Lead)) == 0


def test_message_becomes_lead_and_notifies(url, db):
    c = app_client(url)
    r = post(c, phone="0100 123 4567", company="Mona Store", service="WooCommerce store", page=f"{SITE}/#contact")
    assert r.status_code == 200 and r.json() == {"ok": True} and r.headers["access-control-allow-origin"] == SITE
    lead = db.scalars(select(Lead)).one()
    assert (lead.name, lead.contact_name, lead.email, lead.phone, lead.source, lead.stage, lead.service) == (
        "Mona Store", "Mona Adel", "mona@shop.example", "+201001234567", "website", "new", "WooCommerce store")
    assert "عاوزة متجر ووكومرس" in lead.notes and "#contact" in lead.notes
    notes = db.scalars(select(Notification).where(Notification.type == "lead.received")).all()
    assert len(notes) == 2 and {n.link for n in notes} == {f"/leads/{lead.id}"}   # everyone who can read leads
    assert db.scalar(select(AuditLog.action).where(AuditLog.entity_id == lead.id)) == "intake.received"

    # Same person again (JSON this time, server-to-server: no Origin): added to the same lead, not a new one.
    r = c.post(FORM, json={"key": KEY, "name": "Mona", "email": "MONA@shop.example", "message": "متابعة"})
    assert r.status_code == 200
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Lead)) == 1
    assert "متابعة" in db.scalars(select(LeadActivity.body)).one()

    # A phone number that is not valid is kept as written for a person to fix.
    assert post(c, email="other@x.example", phone="12").status_code == 200
    odd = db.scalars(select(Lead).where(Lead.email == "other@x.example")).one()
    assert odd.phone is None and "Phone as written: 12" in odd.notes


def test_spam_field_and_limits(url, db):
    c = app_client(url)
    r = post(c, url="http://spam.example")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert db.scalar(select(func.count()).select_from(Lead)) == 0

    # Per address: the visitor's IP comes through this PC's proxy.
    local = app_client(url, peer=("127.0.0.1", 50000), intake_per_address_per_hour=2)
    ip = {"Origin": SITE, "X-Forwarded-For": "203.0.113.50"}
    data = {"key": KEY, "name": "A", "email": "a@a.example"}
    assert [local.post(FORM, data=data, headers=ip).status_code for _ in range(3)] == [200, 200, 429]
    assert local.post(FORM, data=data, headers={**ip, "X-Forwarded-For": "203.0.113.51"}).status_code == 200

    # All addresses together.
    used = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action.in_(("intake.received", "intake.spam"))))
    capped = app_client(url, intake_per_hour=used)
    r = post(capped, email="late@x.example")
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_many"


def test_online_status_for_settings(url, db):
    c = app_client(url, session_cookie_secure=False)  # the test client talks plain http
    assert c.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}).status_code == 200
    s = c.get("/api/v1/online/status").json()
    assert s["https"] and s["reachable_outside"] and s["intake_enabled"] and s["secure_cookies"] is False
    assert s["intake_url"] == "https://pc.tail1234.ts.net:8443/intake/website" and s["intake_key"] == KEY
    assert s["received_30_days"] >= 1 and s["last_received_at"]
    v = app_client(url, session_cookie_secure=False)
    assert v.post("/api/v1/auth/login", json={"email": VIEWER[0], "password": VIEWER[1]}).status_code == 200
    assert v.get("/api/v1/online/status").status_code == 403
