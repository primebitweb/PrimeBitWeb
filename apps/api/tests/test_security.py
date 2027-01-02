"""Phase 14 (final QA): every route checked at once — sign-in required, a viewer cannot change anything but their own
profile and notifications, cross-site writes are refused, safe headers on every answer."""

import logging
import re
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from tests.conftest import needs_db, temp_database

pytestmark = needs_db
ORIGIN = {"Origin": "http://localhost:3000"}
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
PUBLIC = {("GET", "/"), ("GET", "/api/v1/health"), ("GET", "/api/v1/intake/ping"), ("POST", "/api/v1/auth/login"),
          ("POST", "/api/v1/auth/logout"), ("POST", "/api/v1/intake/website")}
SELF_SERVICE = {("PATCH", "/api/v1/auth/me"), ("POST", "/api/v1/auth/change-password"), ("POST", "/api/v1/auth/login"),
                ("POST", "/api/v1/notifications/read-all"), ("POST", "/api/v1/notifications/{notification_id}/read"),
                ("POST", "/api/v1/notifications/{notification_id}/unread"), ("POST", "/api/v1/push/subscriptions"),
                ("DELETE", "/api/v1/push/subscriptions/{sub_id}"), ("POST", "/api/v1/push/unsubscribe"), ("POST", "/api/v1/push/test"),
                ("POST", "/api/v1/approvals/{approval_id}/cancel"),   # only one's own requests (404 for others')
                ("POST", "/api/v1/intake/website")}


def fill(p: str) -> str:
    return re.sub(r"\{[^}]+\}", lambda x: "mansoura" if "key" in x.group(0) else str(uuid.uuid4()), p)


@pytest.fixture(scope="module")
def app():
    logging.disable(logging.CRITICAL)
    with temp_database("test_security") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield create_app(Settings(app_env="test", database_url=u, workflow_worker=False))
    logging.disable(logging.NOTSET)


def ops(c):
    return [(m.upper(), p) for p, d in c.get("/api/openapi.json").json()["paths"].items() for m in d]


def test_every_route_needs_sign_in(app):
    c = TestClient(app)
    found = ops(c)
    assert len(found) > 150
    open_ = {(m, p) for m, p in found if c.request(m, fill(p), headers=ORIGIN, json={}).status_code != 401}
    assert open_ == PUBLIC


def test_viewer_changes_nothing_but_their_own_things_and_cross_site_is_refused(app):
    v = TestClient(app)
    assert v.post("/api/v1/auth/login", json={"email": VIEWER[0], "password": VIEWER[1]}, headers=ORIGIN).status_code == 200
    writes = [(m, p) for m, p in ops(v) if m != "GET" and p != "/api/v1/auth/logout"]
    allowed = {(m, p) for m, p in writes if v.request(m, fill(p), headers=ORIGIN, json={}).status_code != 403}
    assert allowed <= SELF_SERVICE, allowed - SELF_SERVICE
    cross = {(m, p) for m, p in writes if v.request(m, fill(p), headers={"Origin": "https://evil.example"}, json={}).status_code != 403}
    assert cross == {("POST", "/api/v1/intake/website")}   # the website form checks its own key and origins


def test_safe_headers(app):
    c = TestClient(app)
    for r in (c.get("/api/v1/health"), c.get("/api/v1/auth/me")):
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
        assert r.headers["referrer-policy"] == "no-referrer" and r.headers["cache-control"] == "no-store"
    assert "set-cookie" not in c.get("/api/v1/health").headers


def hidden_routes(routes, prefix=""):
    """Routes left out of the OpenAPI schema (the checks above only see the schema)."""
    found = set()
    for r in routes:
        if hasattr(r, "original_router"):   # an included router
            found |= hidden_routes(r.original_router.routes, prefix + r.include_context.prefix)
        elif getattr(r, "include_in_schema", True) is False and prefix:
            found |= {(m, prefix + r.path) for m in r.methods if m != "HEAD"}
    return found


def test_hidden_routes_are_only_the_unsubscribe_link(app):
    assert hidden_routes(app.router.routes) == {("GET", "/api/v1/intake/unsubscribe")}
    c = TestClient(app)
    for t in ("", "x", "a.b.c", "' or 1=1 --"):   # public by design: only a signed token does anything
        r = c.get("/api/v1/intake/unsubscribe", params={"t": t})
        assert r.status_code == 404 and "Traceback" not in r.text and "set-cookie" not in r.headers
