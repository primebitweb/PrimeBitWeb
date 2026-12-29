"""Phase 10.1: services and packages catalog — API, validation, permissions, audit."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, Service
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/services"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_services") as u:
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
        s.execute(delete(Service))
        s.commit()
        yield s
    eng.dispose()


def client(url, who=CEO):
    c = TestClient(create_app(Settings(app_env="test", database_url=url)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


STORE = {"name": "  WooCommerce   Store ", "name_ar": "متجر ووكومرس", "category": "online_store", "pricing": "starting_from",
         "description": "Full online store", "includes": ["Up to 50 products", "  Payment gateway  ", ""], "delivery_days": 30,
         "prices": [{"currency": "EGP", "amount": "45000"}, {"currency": "SAR", "amount": "6500.50"}]}


def test_create_read_list(url, db):
    c = client(url)
    r = c.post(BASE, json=STORE, headers=ORIGIN)
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["code"].startswith("SRV-") and s["name"] == "WooCommerce Store" and s["includes"] == ["Up to 50 products", "Payment gateway"]
    assert s["prices"] == [{"currency": "EGP", "amount": "45000.00"}, {"currency": "SAR", "amount": "6500.50"}] and s["active"]
    c.post(BASE, json={"name": "Hosting", "category": "hosting", "pricing": "yearly", "prices": [{"currency": "EGP", "amount": 3000}]}, headers=ORIGIN)
    c.post(BASE, json={"name": "Old landing", "category": "landing_page", "active": False}, headers=ORIGIN)
    names = lambda **q: [x["name"] for x in c.get(BASE, params=q).json()["items"]]  # noqa: E731
    assert names() == ["Hosting", "WooCommerce Store", "Old landing"]              # hidden ones last
    assert names(active=True) == ["Hosting", "WooCommerce Store"] and names(active=False) == ["Old landing"]
    assert names(currency="SAR") == ["WooCommerce Store"] and names(category="hosting") == ["Hosting"]
    assert names(q="متجر") == ["WooCommerce Store"] and names(q="full online") == ["WooCommerce Store"]
    assert c.get(f"{BASE}/{s['id']}").json()["description"] == "Full online store"
    assert client(url, VIEWER).get(BASE).status_code == 200                            # the viewer can read the catalog


def test_validation(url, db):
    c = client(url)
    assert c.post(BASE, json=STORE, headers=ORIGIN).status_code == 201
    assert c.post(BASE, json={**STORE, "name": "woocommerce store"}, headers=ORIGIN).json()["detail"]["code"] == "name_taken"
    bad = [
        {"name": "X", "prices": [{"currency": "EGP", "amount": 1}, {"currency": "EGP", "amount": 2}]},   # one price per currency
        {"name": "X", "prices": [{"currency": "EGP", "amount": 0}]},
        {"name": "X", "prices": [{"currency": "XYZ", "amount": 5}]},
        {"name": "X", "prices": [{"currency": "EGP", "amount": "1.234"}]},
        {"name": "X", "category": "magic"}, {"name": "X", "pricing": "free"}, {"name": "X", "delivery_days": 0},
        {"name": "   "}, {"name": "X", "includes": ["x"] * 21},
    ]
    for body in bad:
        assert c.post(BASE, json=body, headers=ORIGIN).status_code == 422, body
    assert c.get(f"{BASE}/not-a-uuid").status_code == 404


def test_update_prices_hide_delete_and_audit(url, db):
    c = client(url)
    s = c.post(BASE, json=STORE, headers=ORIGIN).json()
    r = c.patch(f"{BASE}/{s['id']}", json={"prices": [{"currency": "EGP", "amount": 50000}, {"currency": "USD", "amount": 1200}]}, headers=ORIGIN)
    assert r.json()["prices"] == [{"currency": "EGP", "amount": "50000.00"}, {"currency": "USD", "amount": "1200.00"}]   # SAR removed
    assert c.patch(f"{BASE}/{s['id']}", json={"active": False}, headers=ORIGIN).json()["active"] is False
    assert c.patch(f"{BASE}/{s['id']}", json={"name": None}, headers=ORIGIN).status_code == 422
    v = client(url, VIEWER)
    assert v.patch(f"{BASE}/{s['id']}", json={"active": True}, headers=ORIGIN).status_code == 403
    assert v.post(BASE, json={"name": "Y"}, headers=ORIGIN).status_code == 403
    assert v.delete(f"{BASE}/{s['id']}", headers=ORIGIN).status_code == 403
    assert c.delete(f"{BASE}/{s['id']}", headers=ORIGIN).status_code == 204
    assert c.get(f"{BASE}/{s['id']}").status_code == 404
    import uuid
    sid = uuid.UUID(s["id"])
    actions = [a for (a,) in db.execute(select(AuditLog.action).where(AuditLog.entity_id == sid).order_by(AuditLog.occurred_at))]
    assert actions == ["service.created", "service.updated", "service.hidden", "service.deleted"]
    upd = db.scalar(select(AuditLog).where(AuditLog.action == "service.updated", AuditLog.entity_id == sid))
    assert upd.details["changes"]["prices"] == [{"EGP": "45000.00", "SAR": "6500.50"}, {"EGP": "50000.00", "USD": "1200.00"}]


def test_services_import_adds_missing_only(url, db, capsys):
    """scripts/services-import.ps1: the starting catalog is valid, added once, and never overwrites an edited service."""
    import json

    from app.cli import services_import
    from app.db.seed import SEEDS

    seed = json.loads((SEEDS / "services.json").read_text(encoding="utf-8"))["services"]
    names = [s["name"] for s in seed]
    assert len(names) == len(set(n.lower() for n in names))
    assert all({"EGP", "SAR", "USD"} <= set(s["prices"]) for s in seed)

    db.add(Service(name=seed[0]["name"].upper(), category="website", pricing="fixed", includes=[]))  # already there, edited by the CEO
    db.commit()
    assert services_import(db) == 0
    out = capsys.readouterr().out
    assert f"{len(seed) - 1} added, 1 already" in out
    rows = {s.name: s for s in db.scalars(select(Service)).all()}
    assert len(rows) == len(seed)
    assert rows[seed[0]["name"].upper()].prices == []  # left as it is
    store = rows["Store Pro — growing store"]
    assert {p.currency: int(p.amount) for p in store.prices} == {"EGP": 55000, "SAR": 12000, "USD": 2400}
    assert store.code.startswith("SRV-") and store.delivery_days == 42 and store.includes
    assert rows["Development hour"].pricing == "hourly" and rows["Care — monthly maintenance"].pricing == "monthly"
    logged = db.scalars(select(AuditLog).where(AuditLog.action == "service.created", AuditLog.actor_label == "cli services-import")).all()
    assert len(logged) == len(seed) - 1
    assert services_import(db) == 0  # second run adds nothing
    assert "0 added" in capsys.readouterr().out
