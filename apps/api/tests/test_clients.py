"""Phase 5.3: clients — CRUD, validation, uniqueness, search/filters/paging, permissions, audit."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, User
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/clients"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_clients") as u:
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


def client(url, who=None):
    c = TestClient(create_app(Settings(app_env="test", database_url=url)))
    if who:
        assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


@pytest.fixture(scope="module")
def ceo(url):
    return client(url, CEO)


def last(db, action):
    db.expire_all()
    return db.scalar(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()))


def new(ceo, **kw):
    r = ceo.post(BASE, json={"name": "Client", **kw}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- create ----------

def test_create_full_client(ceo, db):
    owner = str(db.scalar(select(User.id).where(User.email == CEO[0])))
    c = new(
        ceo, name="  Nile   Pharma  ", contact_name="Mohamed Adel", email="Mohamed@NilePharma.com", phone="+20 100 123 4567",
        website="nilepharma.com", country="Egypt", city="Mansoura", industry="Healthcare", source="referral",
        preferred_language="ar", notes="Needs a WooCommerce store.\nBudget in Q1.", owner_user_id=owner,
    )
    assert c["name"] == "Nile Pharma" and c["email"] == "mohamed@nilepharma.com" and c["website"] == "https://nilepharma.com"
    assert c["status"] == "active" and c["owner"]["email"] == CEO[0] and c["created_by"]["email"] == CEO[0]
    assert c["notes"] == "Needs a WooCommerce store.\nBudget in Q1."
    e = last(db, "client.created")
    assert e.details["name"] == "Nile Pharma" and str(e.entity_id) == c["id"]
    got = ceo.get(f"{BASE}/{c['id']}").json()
    assert got["phone"] == "+201001234567" and got["industry"] == "Healthcare"  # stored in international format


def test_create_minimal_defaults(ceo):
    c = new(ceo, name="Minimal Co", contact_name="  ", email="")
    assert c["contact_name"] is None and c["email"] is None and c["source"] == "other" and c["preferred_language"] == "ar" and c["owner"] is None


@pytest.mark.parametrize(
    "body,status,code",
    [
        ({"name": ""}, 422, None),
        ({"name": "   "}, 422, None),
        ({"name": "X", "email": "not-an-email"}, 422, None),
        ({"name": "X", "phone": "call me"}, 422, "invalid_phone"),
        ({"name": "X", "phone": "+1-2"}, 422, "invalid_phone"),
        ({"name": "X", "phone": "+20 123"}, 422, "invalid_phone"),  # too short for Egypt
        ({"name": "X", "phone": "+20 100 123 4567 89"}, 422, "invalid_phone"),  # too long
        ({"name": "X", "phone": "+20 190 123 4567"}, 422, "invalid_phone"),  # no Egyptian mobile starts with 19
        ({"name": "X", "phone": "+966 10 123 4567"}, 422, "invalid_phone"),  # not a valid Saudi number
        ({"name": "X", "phone": "0100 123 4567"}, 422, "invalid_phone"),  # national number without country
        ({"name": "X", "phone": "123456789", "phone_country": "EG"}, 422, "invalid_phone"),
        ({"name": "X", "phone": "0100 123 4567", "phone_country": "Egypt"}, 422, None),
        ({"name": "X", "website": "javascript:alert(1)"}, 422, "invalid_website"),
        ({"name": "X", "website": "ftp://files.example.com"}, 422, "invalid_website"),
        ({"name": "X", "website": "not a site"}, 422, "invalid_website"),
        ({"name": "X", "website": "https://user:pw@example.com"}, 422, "invalid_website"),
        ({"name": "X", "status": "lead"}, 422, None),
        ({"name": "X", "source": "tv"}, 422, None),
        ({"name": "X", "owner_user_id": "00000000-0000-0000-0000-000000000001"}, 422, "invalid_owner"),
        ({"name": "nile pharma"}, 409, "name_taken"),
        ({"name": "Other", "email": "MOHAMED@nilepharma.com"}, 409, "email_taken"),
        ({"name": "X", "notes": "x" * 5001}, 422, None),
    ],
)
def test_create_validation(ceo, body, status, code):
    r = ceo.post(BASE, json=body, headers=ORIGIN)
    assert r.status_code == status, r.text
    if code:
        assert r.json()["detail"]["code"] == code


@pytest.mark.parametrize(
    "phone,country,stored",
    [
        ("+20 100 123 4567", None, "+201001234567"),
        ("0020 100-123-4567", None, "+201001234567"),
        ("0100 123 4567", "EG", "+201001234567"),
        ("02 2345 6789", "eg", "+20223456789"),  # Cairo landline
        ("+966 50 123 4567", None, "+966501234567"),
        ("050 123 4567", "SA", "+966501234567"),
        ("+971 50 123 4567", None, "+971501234567"),
        ("(201) 555-0123", "US", "+12015550123"),
    ],
)
def test_phone_numbers_by_country(ceo, phone, country, stored):
    body = {"name": f"Phone {stored} {country}", "phone": phone}
    if country:
        body["phone_country"] = country
    c = new(ceo, **body)
    assert c["phone"] == stored
    assert ceo.delete(f"{BASE}/{c['id']}", headers=ORIGIN).status_code == 204


def test_phone_update_and_search(ceo):
    c = new(ceo, name="Phone Update Co", phone="+201001234567")
    r = ceo.patch(f"{BASE}/{c['id']}", json={"phone": "011 2345 6789", "phone_country": "EG"}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["phone"] == "+201123456789"
    assert ceo.patch(f"{BASE}/{c['id']}", json={"phone": "+20 11"}, headers=ORIGIN).json()["detail"]["code"] == "invalid_phone"
    for q in ("011 2345", "+20 112", "00201123", "1123456789"):
        assert [x["name"] for x in ceo.get(BASE, params={"q": q}).json()["items"]] == ["Phone Update Co"], q
    assert ceo.patch(f"{BASE}/{c['id']}", json={"phone": None}, headers=ORIGIN).json()["phone"] is None
    ceo.delete(f"{BASE}/{c['id']}", headers=ORIGIN)


def test_inactive_owner_rejected(ceo, db):
    viewer_id = db.scalar(select(User.id).where(User.email == VIEWER[0]))
    db.execute(update(User).where(User.id == viewer_id).values(is_active=False))
    db.commit()
    try:
        r = ceo.post(BASE, json={"name": "Owner Test", "owner_user_id": str(viewer_id)}, headers=ORIGIN)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_owner"
    finally:
        db.execute(update(User).where(User.id == viewer_id).values(is_active=True))
        db.commit()


# ---------- read ----------

def test_list_search_filters_paging(ceo):
    for i, (src, st) in enumerate([("website", "active"), ("website", "on_hold"), ("event", "former")]):
        new(ceo, name=f"Paging {i}", source=src, status=st, city="Cairo" if i == 0 else "Alexandria")
    all_ = ceo.get(BASE).json()
    assert all_["total"] >= 5 and [c["name"].lower() for c in all_["items"]] == sorted(c["name"].lower() for c in all_["items"])
    assert {c["name"] for c in ceo.get(BASE, params={"source": "website"}).json()["items"]} == {"Paging 0", "Paging 1"}
    assert [c["name"] for c in ceo.get(BASE, params={"status": "former"}).json()["items"]] == ["Paging 2"]
    assert [c["name"] for c in ceo.get(BASE, params={"q": "cairo"}).json()["items"]] == ["Paging 0"]
    assert [c["name"] for c in ceo.get(BASE, params={"q": "MOHAMED"}).json()["items"]] == ["Nile Pharma"]
    assert [c["name"] for c in ceo.get(BASE, params={"q": "100 123"}).json()["items"]] == ["Nile Pharma"]
    page = ceo.get(BASE, params={"limit": 2, "offset": 2, "q": "paging"}).json()
    assert page["total"] == 3 and len(page["items"]) == 1 and page["items"][0]["name"] == "Paging 2"
    assert ceo.get(BASE, params={"sort": "recent"}).json()["items"][0]["name"] == "Paging 2"
    assert all(c["owner"] is None for c in ceo.get(BASE, params={"owner": "none"}).json()["items"])
    assert ceo.get(BASE, params={"owner": "abc"}).status_code == 422
    assert ceo.get(BASE, params={"limit": 101}).status_code == 422


def test_unknown_client(ceo):
    assert ceo.get(f"{BASE}/00000000-0000-0000-0000-000000000000").json()["detail"]["code"] == "client_not_found"
    assert ceo.get(f"{BASE}/not-a-uuid").status_code == 404


# ---------- update ----------

def find(ceo, name):
    return next(c for c in ceo.get(BASE, params={"q": name}).json()["items"] if c["name"] == name)


def test_update_and_audit(ceo, db):
    c = find(ceo, "Nile Pharma")
    r = ceo.patch(f"{BASE}/{c['id']}", json={"city": "Cairo", "website": "http://www.nilepharma.com/ar", "owner_user_id": None}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json()["city"] == "Cairo" and r.json()["website"] == "http://www.nilepharma.com/ar" and r.json()["owner"] is None
    e = last(db, "client.updated")
    assert set(e.details["changes"]) == {"city", "website", "owner_user_id"} and e.details["changes"]["city"] == ["Mansoura", "Cairo"]


def test_status_change_is_its_own_action(ceo, db):
    c = find(ceo, "Minimal Co")
    assert ceo.patch(f"{BASE}/{c['id']}", json={"status": "on_hold"}, headers=ORIGIN).json()["status"] == "on_hold"
    assert last(db, "client.status_changed").details["changes"]["status"] == ["active", "on_hold"]


def test_rename_case_only_and_uniqueness(ceo):
    c = find(ceo, "Minimal Co")
    assert ceo.patch(f"{BASE}/{c['id']}", json={"name": "MINIMAL CO"}, headers=ORIGIN).status_code == 200  # same client, new case
    r = ceo.patch(f"{BASE}/{c['id']}", json={"name": "Nile pharma"}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "name_taken"
    r = ceo.patch(f"{BASE}/{c['id']}", json={"email": "mohamed@nilepharma.com"}, headers=ORIGIN)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "email_taken"
    ceo.patch(f"{BASE}/{c['id']}", json={"name": "Minimal Co"}, headers=ORIGIN)


def test_update_validation(ceo):
    c = find(ceo, "Minimal Co")
    for body, code in [({"name": None}, "required"), ({"status": None}, "required"), ({"phone": "abc"}, "invalid_phone")]:
        r = ceo.patch(f"{BASE}/{c['id']}", json=body, headers=ORIGIN)
        assert r.status_code == 422 and r.json()["detail"]["code"] == code
    assert ceo.patch(f"{BASE}/{c['id']}", json={"status": "lead"}, headers=ORIGIN).status_code == 422


def test_no_change_no_audit(ceo, db):
    c = find(ceo, "Minimal Co")
    db.expire_all()
    before = db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1))
    ceo.patch(f"{BASE}/{c['id']}", json={"name": "Minimal Co", "email": None}, headers=ORIGIN)
    db.expire_all()
    assert db.scalar(select(AuditLog.id).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(1)) == before


def test_long_notes_are_shortened_in_audit(ceo, db):
    c = new(ceo, name="Notes Co", notes="n" * 600)
    assert len(ceo.get(f"{BASE}/{c['id']}").json()["notes"]) == 600
    assert len(last(db, "client.created").details["notes"]) == 201


# ---------- delete / permissions / dashboard ----------

def test_delete(ceo, db):
    c = find(ceo, "Notes Co")
    assert ceo.delete(f"{BASE}/{c['id']}", headers=ORIGIN).status_code == 204
    assert ceo.get(f"{BASE}/{c['id']}").status_code == 404
    assert last(db, "client.deleted").details["name"] == "Notes Co"
    assert ceo.delete(f"{BASE}/{c['id']}", headers=ORIGIN).status_code == 404


def test_permissions(url):
    v = client(url, VIEWER)
    c = v.get(BASE).json()["items"][0]
    assert v.get(f"{BASE}/{c['id']}").status_code == 200
    assert v.post(BASE, json={"name": "Nope"}, headers=ORIGIN).status_code == 403
    assert v.patch(f"{BASE}/{c['id']}", json={"city": "X"}, headers=ORIGIN).status_code == 403
    assert v.delete(f"{BASE}/{c['id']}", headers=ORIGIN).status_code == 403
    assert client(url).get(BASE).status_code == 401
    other = TestClient(create_app(Settings(app_env="test", database_url=url)))
    other.post("/api/v1/auth/login", json={"email": CEO[0], "password": CEO[1]}, headers=ORIGIN)
    assert other.post(BASE, json={"name": "CSRF"}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_dashboard_clients_block(ceo, url):
    d = ceo.get("/api/v1/dashboard/summary").json()["clients"]
    total = ceo.get(BASE).json()["total"]
    assert d["total"] == total and sum(d["by_status"].values()) == total and d["new_last_30_days"] == total
    assert client(url, VIEWER).get("/api/v1/dashboard/summary").json()["clients"]["total"] == total
