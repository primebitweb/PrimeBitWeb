"""Phase 10.2: quotations — lines from the catalog, totals computed by the platform, status flow, copies, AI drafts."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import Agent, AgentTask, AuditLog, Client, Lead, Quotation, Service, ServicePrice
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/quotations"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_quotations") as u:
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
        for m in (Quotation, AgentTask, Service, Lead, Client):
            s.execute(delete(m))
        biz = Service(name="Business site", name_ar="موقع الأعمال", category="website", pricing="fixed", includes=["10 pages", "Blog"])
        biz.prices = [ServicePrice(currency="EGP", amount=Decimal("25000")), ServicePrice(currency="SAR", amount=Decimal("5500"))]
        care = Service(name="Care", name_ar="العناية", category="maintenance", pricing="monthly", includes=[])
        care.prices = [ServicePrice(currency="SAR", amount=Decimal("350"))]
        egp_only = Service(name="Extra page", category="other", pricing="fixed", includes=[])
        egp_only.prices = [ServicePrice(currency="EGP", amount=Decimal("1500"))]
        lead = Lead(name="HBR Clinics", contact_name="Fatma", email="f@hbr.example", phone="+966500000000", currency="SAR", stage="qualified")
        cl = Client(name="Nile Shop", email="hi@nile.example", preferred_language="en")
        s.add_all([biz, care, egp_only, lead, cl])
        s.commit()
        yield s
    eng.dispose()


def client(url, who=CEO):
    c = TestClient(create_app(Settings(app_env="test", database_url=url)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def ids(db):
    svc = {s.name: str(s.id) for s in db.scalars(select(Service))}
    return svc, str(db.scalar(select(Lead.id))), str(db.scalar(select(Client.id)))


def test_create_from_catalog_with_totals(url, db):
    svc, lead, _ = ids(db)
    c = client(url)
    r = c.post(BASE, json={"title": "  HBR   booking site ", "lead_id": lead, "discount_type": "percent", "discount_value": "10", "tax_rate": "15",
                           "tax_label": "VAT", "items": [{"service_id": svc["Business site"]}, {"service_id": svc["Care"], "quantity": 2},
                                                         {"name": "Booking form", "unit_price": "1000.5"}]}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    q = r.json()
    assert q["code"].startswith("QUO-") and q["status"] == "draft" and q["title"] == "HBR booking site"
    assert q["currency"] == "SAR" and q["language"] == "ar"                       # the lead's currency; Arabic by default
    assert q["customer"] == {"kind": "lead", "id": lead, "name": "HBR Clinics", "contact": "Fatma", "email": "f@hbr.example", "phone": "+966500000000"}
    a, b, x = q["items"]
    assert (a["name"], a["service_code"], a["description"], a["unit_price"], a["pricing"]) == ("موقع الأعمال", a["service_code"], "10 pages · Blog", "5500.00", "fixed")
    assert a["service_code"].startswith("SRV-")
    assert (b["name"], b["quantity"], b["line_total"], b["pricing"]) == ("العناية", "2.00", "700.00", "monthly")
    assert (x["name"], x["service_code"], x["line_total"]) == ("Booking form", None, "1000.50")
    # 5500 + 700 + 1000.50 = 7200.50; -10% = 720.05; tax 15% of 6480.45 = 972.07 (rounded half up); total 7452.52
    assert (q["subtotal"], q["discount_amount"], q["tax_amount"], q["total"]) == ("7200.50", "720.05", "972.07", "7452.52")
    assert q["recurring_monthly"] == "700.00" and q["recurring_yearly"] == "0.00"
    assert date.fromisoformat(q["valid_until"]) - date.fromisoformat(q["issue_date"]) == timedelta(days=14)
    assert q["terms"].startswith("الدفع على 3 مراحل: 50%") and q["company"]["name"] == "PrimeBitWeb" and q["is_expired"] is False
    # a client's quotation takes the client's language; currency EGP when none is given
    _, _, cl = ids(db)
    r = c.post(BASE, json={"title": "Store", "client_id": cl, "items": [{"service_id": svc["Extra page"], "quantity": 3}]}, headers=ORIGIN)
    q2 = r.json()
    assert (q2["currency"], q2["language"], q2["total"], q2["items"][0]["name"]) == ("EGP", "en", "4500.00", "Extra page")
    assert q2["terms"].startswith("Payment in 3 stages")
    assert client(url, VIEWER).get(f"{BASE}/{q['id']}").status_code == 200
    assert client(url, VIEWER).post(BASE, json={"title": "x", "lead_id": lead}, headers=ORIGIN).status_code == 403


def test_validation(url, db):
    svc, lead, cl = ids(db)
    c = client(url)

    def err(body):
        r = c.post(BASE, json={"title": "Q", **body}, headers=ORIGIN)
        assert r.status_code == 422, r.text
        d = r.json()["detail"]
        return d["code"] if isinstance(d, dict) else "invalid"

    assert err({}) == "customer_required"
    assert err({"lead_id": lead, "client_id": cl}) == "customer_conflict"
    assert err({"lead_id": "00000000-0000-0000-0000-000000000000"}) == "customer_not_found"
    assert err({"lead_id": lead, "items": [{"service_id": svc["Extra page"]}]}) == "no_price_in_currency"   # no SAR price
    assert err({"lead_id": lead, "items": [{"service_id": "00000000-0000-0000-0000-000000000000"}]}) == "service_not_found"
    assert err({"lead_id": lead, "items": [{"name": "X"}]}) == "required"
    assert err({"lead_id": lead, "items": [{"unit_price": 5}]}) == "required"
    assert err({"lead_id": lead, "items": [{"name": "X", "unit_price": 100}], "discount_type": "amount", "discount_value": 101}) == "discount_too_large"
    assert err({"lead_id": lead, "discount_type": "percent", "discount_value": 101}) == "discount_too_large"
    assert err({"lead_id": lead, "issue_date": "2026-12-10", "valid_until": "2026-12-09"}) == "valid_before_issue"
    for bad in ({"lead_id": lead, "currency": "XYZ"}, {"lead_id": lead, "tax_rate": 101}, {"lead_id": lead, "items": [{"name": "X", "unit_price": -1}]},
                {"lead_id": lead, "items": [{"name": "X", "unit_price": 1, "quantity": 0}]}, {"lead_id": lead, "items": [{"name": "X", "unit_price": "1.005"}]}):
        assert err(bad) == "invalid"
    # a catalog line with no price in the currency is fine when the price is typed
    r = c.post(BASE, json={"title": "Q", "lead_id": lead, "items": [{"service_id": svc["Extra page"], "unit_price": 300}]}, headers=ORIGIN)
    assert r.status_code == 201 and r.json()["total"] == "300.00"
    assert c.get(f"{BASE}/nope").status_code == 404


def test_edit_status_copy_delete_and_audit(url, db):
    svc, lead, cl = ids(db)
    c = client(url)
    q = c.post(BASE, json={"title": "Q", "lead_id": lead}, headers=ORIGIN).json()
    path = f"{BASE}/{q['id']}"
    assert c.post(f"{path}/status", json={"status": "sent"}, headers=ORIGIN).json()["detail"]["code"] == "empty_quotation"
    assert c.patch(path, json={"currency": "EGP"}, headers=ORIGIN).status_code == 200          # no lines yet: fine
    r = c.patch(path, json={"items": [{"service_id": svc["Business site"]}], "discount_type": "amount", "discount_value": 1000}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["total"] == "24000.00"
    assert c.patch(path, json={"currency": "SAR"}, headers=ORIGIN).json()["detail"]["code"] == "currency_with_items"
    r = c.patch(path, json={"currency": "SAR", "items": [{"service_id": svc["Business site"]}], "discount_type": "none", "client_id": cl}, headers=ORIGIN)
    assert r.status_code == 200 and (r.json()["total"], r.json()["customer"]["kind"], r.json()["customer"]["name"]) == ("5500.00", "client", "Nile Shop")
    assert c.patch(path, json={"title": None}, headers=ORIGIN).status_code == 422
    sent = c.post(f"{path}/status", json={"status": "sent"}, headers=ORIGIN).json()
    assert sent["status"] == "sent" and sent["sent_at"]
    assert c.patch(path, json={"notes": "x"}, headers=ORIGIN).json()["detail"]["code"] == "not_draft"   # stays as the client got it
    assert c.delete(path, headers=ORIGIN).json()["detail"]["code"] == "not_draft"
    assert c.post(f"{path}/status", json={"status": "draft"}, headers=ORIGIN).json()["detail"]["code"] == "status_not_allowed"
    copy = c.post(f"{path}/duplicate", headers=ORIGIN).json()
    assert copy["status"] == "draft" and copy["code"] != q["code"] and copy["total"] == "5500.00" and copy["items"][0]["name"] == "موقع الأعمال"
    acc = c.post(f"{path}/status", json={"status": "accepted"}, headers=ORIGIN).json()
    assert acc["status"] == "accepted" and acc["decided_at"]
    assert c.post(f"{path}/status", json={"status": "rejected"}, headers=ORIGIN).status_code == 409
    assert c.delete(f"{BASE}/{copy['id']}", headers=ORIGIN).status_code == 204
    assert client(url, VIEWER).post(f"{path}/duplicate", headers=ORIGIN).status_code == 403
    actions = [a.action for a in db.scalars(select(AuditLog).where(AuditLog.entity_type == "quotation").order_by(AuditLog.occurred_at))]
    for a in ("quotation.created", "quotation.updated", "quotation.sent", "quotation.duplicated", "quotation.accepted", "quotation.deleted"):
        assert a in actions


def test_list_filters_and_expiry(url, db):
    svc, lead, cl = ids(db)
    c = client(url)
    mk = lambda **b: c.post(BASE, json={"items": [{"service_id": svc["Business site"]}], **b}, headers=ORIGIN).json()  # noqa: E731
    a = mk(title="Clinic site", lead_id=lead)
    b = mk(title="Shop site", client_id=cl)
    c.post(f"{BASE}/{b['id']}/status", json={"status": "sent"}, headers=ORIGIN)
    db.execute(Quotation.__table__.update().where(Quotation.number == int(b["code"][4:])).values(issue_date=date(2026, 1, 1), valid_until=date(2026, 1, 15)))
    db.commit()
    codes = lambda **p: [x["code"] for x in c.get(BASE, params=p).json()["items"]]  # noqa: E731
    assert codes() == [b["code"], a["code"]]                                       # newest first
    assert codes(status="expired") == [b["code"]] and codes(status="draft") == [a["code"]] and codes(status="open") == [b["code"], a["code"]]
    assert codes(q="clinic") == [a["code"]] and codes(q="nile") == [b["code"]] and codes(q=b["code"].lower()) == [b["code"]]
    assert codes(lead_id=lead) == [a["code"]] and codes(client_id=cl) == [b["code"]]
    assert c.get(f"{BASE}/{b['id']}").json()["is_expired"] is True


def test_from_sales_manager_draft(url, db):
    svc, lead, _ = ids(db)
    sm = db.scalar(select(Agent).where(Agent.key == "sales-manager"))
    content = ("عرض مبدئي: باقة الأعمال (SRV-%04d) بسعر 5,500 ريال + العناية (SRV-%04d) 350 ريال شهريًا، "
               "وصفحة إضافية (SRV-%04d) وكمان SRV-9999. الإجمالي 99,999") % tuple(
        db.scalar(select(Service.number).where(Service.name == n)) for n in ("Business site", "Care", "Extra page"))
    task = AgentTask(agent_id=sm.id, kind="lead_strategy", status="succeeded", finished_at=datetime.now(timezone.utc), lead_id=db.scalar(select(Lead.id)),
                     report={"drafts": [{"type": "follow_up", "title": "Follow up", "content": "Hi"},
                                        {"type": "quotation", "title": "عرض مبدئي - نظام الحجز", "content": content}]})
    db.add(task)
    db.commit()
    c = client(url)
    r = c.post(f"{BASE}/from-task", json={"task_id": str(task.id), "draft": 1}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    q = r.json()
    assert q["title"] == "عرض مبدئي - نظام الحجز" and q["customer"]["id"] == lead and q["currency"] == "SAR" and q["language"] == "ar"
    assert [(i["name"], i["unit_price"]) for i in q["items"]] == [("موقع الأعمال", "5500.00"), ("العناية", "350.00"), ("Extra page", "0.00")]
    assert q["total"] == "5850.00" and q["recurring_monthly"] == "350.00"          # priced from the catalog, never from the AI's 99,999
    assert sorted(q["warnings"]) == sorted(["unknown_service:SRV-9999", f"no_price:{q['items'][2]['service_code']}:SAR"])
    assert q["source_task"] == {"id": str(task.id), "code": task.code}
    r = c.post(f"{BASE}/from-task", json={"task_id": str(task.id), "draft": 0}, headers=ORIGIN)
    assert r.status_code == 201 and r.json()["items"] == [] and r.json()["language"] == "en" and r.json()["warnings"] == ["no_services"]
    assert c.post(f"{BASE}/from-task", json={"task_id": str(task.id), "draft": 5}, headers=ORIGIN).json()["detail"]["code"] == "draft_not_found"
    assert c.post(f"{BASE}/from-task", json={"task_id": "00000000-0000-0000-0000-000000000000"}, headers=ORIGIN).status_code == 404
