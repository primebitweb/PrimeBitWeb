"""Phase 10.3: invoices and payments — from accepted quotations (full or stages), issue/cancel, payments, owed/overdue."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, Client, Invoice, Lead, Payment, Quotation, Service, ServicePrice
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
BASE = "/api/v1/invoices"


@pytest.fixture(scope="module")
def url():
    with temp_database("test_invoices") as u:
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
        for m in (Payment, Invoice, Quotation, Service, Lead, Client):
            s.execute(delete(m))
        biz = Service(name="Business site", name_ar="موقع الأعمال", category="website", pricing="fixed", includes=[])
        biz.prices = [ServicePrice(currency="SAR", amount=Decimal("5500"))]
        care = Service(name="Care", name_ar="العناية", category="maintenance", pricing="monthly", includes=[])
        care.prices = [ServicePrice(currency="SAR", amount=Decimal("350"))]
        s.add_all([biz, care, Lead(name="HBR Clinics", currency="SAR", stage="qualified"), Client(name="Nile Shop", preferred_language="en")])
        s.commit()
        yield s
    eng.dispose()


def client(url, who=CEO):
    c = TestClient(create_app(Settings(app_env="test", database_url=url)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def accepted_quotation(c, db, **extra):
    svc = {s.name: str(s.id) for s in db.scalars(select(Service))}
    lead = str(db.scalar(select(Lead.id)))
    q = c.post("/api/v1/quotations", json={"title": "HBR site", "lead_id": lead, "items": [{"service_id": svc["Business site"]}, {"service_id": svc["Care"]}],
                                           **extra}, headers=ORIGIN).json()
    c.post(f"/api/v1/quotations/{q['id']}/status", json={"status": "sent"}, headers=ORIGIN)
    c.post(f"/api/v1/quotations/{q['id']}/status", json={"status": "accepted"}, headers=ORIGIN)
    return q


def test_full_invoice_issue_and_payments(url, db, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("COMPANY_PAYMENT_INFO", "CIB 1234")
    get_settings.cache_clear()
    c = client(url)
    q = accepted_quotation(c, db, discount_type="amount", discount_value="850", tax_rate="15", tax_label="VAT")
    r = c.post(f"{BASE}/from-quotation", json={"quotation_id": q["id"]}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    inv = r.json()
    assert inv["code"].startswith("INV-") and inv["status"] == "draft" and inv["payment_state"] is None
    assert [i["name"] for i in inv["items"]] == ["موقع الأعمال", "العناية"] and inv["quotation"] == {"id": q["id"], "code": q["code"]}
    assert (inv["subtotal"], inv["discount_amount"], inv["tax_amount"], inv["total"]) == ("5850.00", "850.00", "750.00", "5750.00")
    assert inv["total"] == q["total"] and inv["currency"] == "SAR" and inv["payment_info"] == "CIB 1234"
    assert date.fromisoformat(inv["due_date"]) - date.fromisoformat(inv["issue_date"]) == timedelta(days=7)
    assert c.get(f"/api/v1/quotations/{q['id']}").json()["invoiced_percent"] == "100.00"
    path = f"{BASE}/{inv['id']}"
    pay = lambda **b: c.post(f"{path}/payments", json={"method": "instapay", **b}, headers=ORIGIN)  # noqa: E731
    assert pay(amount="100").json()["detail"]["code"] == "not_issued"
    assert c.patch(path, json={"notes": "Thanks"}, headers=ORIGIN).status_code == 200
    issued = c.post(f"{path}/issue", headers=ORIGIN).json()
    assert issued["status"] == "issued" and issued["payment_state"] == "unpaid" and issued["balance"] == "5750.00"
    assert c.patch(path, json={"notes": "x"}, headers=ORIGIN).json()["detail"]["code"] == "not_draft"
    assert c.delete(path, headers=ORIGIN).json()["detail"]["code"] == "not_draft"
    r = pay(amount="2875", reference=" TX-1 ", paid_on=str(date.today() - timedelta(days=1)))
    assert r.status_code == 201 and r.json()["payment_state"] == "partial" and r.json()["balance"] == "2875.00"
    assert r.json()["payments"][0]["reference"] == "TX-1"
    assert pay(amount="2875.01").json()["detail"]["code"] == "overpayment"
    assert pay(amount="1", paid_on=str(date.today() + timedelta(days=1))).json()["detail"]["code"] == "future_date"
    assert pay(amount="0").status_code == 422 and pay(amount="5", method="gold").status_code == 422
    assert c.post(f"{path}/cancel", headers=ORIGIN).json()["detail"]["code"] == "has_payments"
    done = pay(amount="2875").json()
    assert done["payment_state"] == "paid" and done["balance"] == "0.00" and done["amount_paid"] == "5750.00"
    pid = done["payments"][-1]["id"]
    back = c.delete(f"{path}/payments/{pid}", headers=ORIGIN).json()
    assert back["payment_state"] == "partial" and back["amount_paid"] == "2875.00" and len(back["payments"]) == 1
    assert c.delete(f"{path}/payments/{pid}", headers=ORIGIN).status_code == 404
    assert client(url, VIEWER).get(path).status_code == 200
    assert client(url, VIEWER).post(f"{path}/payments", json={"amount": "1", "method": "cash"}, headers=ORIGIN).status_code == 403
    get_settings.cache_clear()
    actions = {a.action for a in db.scalars(select(AuditLog).where(AuditLog.entity_type == "invoice"))}
    assert {"invoice.created", "invoice.updated", "invoice.issued", "payment.recorded", "payment.deleted"} <= actions


def test_payment_stages_add_up_to_the_quotation(url, db):
    c = client(url)
    q = accepted_quotation(c, db, discount_type="percent", discount_value="3", tax_rate="14")   # net 5850 - 175.50 = 5674.50
    stage = lambda p: c.post(f"{BASE}/from-quotation", json={"quotation_id": q["id"], "percent": p}, headers=ORIGIN)  # noqa: E731
    a = stage("50").json()
    assert a["items"][0]["name"] == f"دفعة 50% من عرض السعر {q['code']}: HBR site"
    assert (a["subtotal"], a["tax_amount"], a["total"]) == ("2837.25", "397.22", "3234.47")
    b = stage("30").json()
    assert b["subtotal"] == "1702.35"
    assert stage("25").json()["detail"]["code"] == "over_invoiced"
    assert stage("100").json()["detail"]["code"] == "over_invoiced"
    # cancelling a stage frees its share; the last stage takes exactly what is left
    c.post(f"{BASE}/{b['id']}/cancel", headers=ORIGIN)
    b2 = stage("30").json()
    last = stage("20").json()
    assert Decimal(a["subtotal"]) + Decimal(b2["subtotal"]) + Decimal(last["subtotal"]) == Decimal("5674.50")
    assert last["subtotal"] == "1134.90"
    assert stage("1").json()["detail"]["code"] == "over_invoiced"
    assert c.get(f"/api/v1/quotations/{q['id']}").json()["invoiced_percent"] == "100.00"
    # only accepted quotations
    lead = str(db.scalar(select(Lead.id)))
    draft_q = c.post("/api/v1/quotations", json={"title": "Q", "lead_id": lead, "items": [{"name": "x", "unit_price": 10}]}, headers=ORIGIN).json()
    assert c.post(f"{BASE}/from-quotation", json={"quotation_id": draft_q["id"]}, headers=ORIGIN).json()["detail"]["code"] == "quotation_not_accepted"
    assert stage("0").status_code == 422 and stage("100.5").status_code == 422


def test_manual_invoice_copy_cancel_and_lists(url, db):
    c = client(url)
    cl = str(db.scalar(select(Client.id)))
    r = c.post(BASE, json={"title": "Care — January", "client_id": cl, "currency": "EGP", "items": [{"name": "Care plan", "pricing": "monthly", "unit_price": "2000"}]}, headers=ORIGIN)
    assert r.status_code == 201, r.text
    inv = r.json()
    assert (inv["language"], inv["terms"].startswith("Please pay"), inv["total"]) == ("en", True, "2000.00")
    assert c.post(f"{BASE}/{inv['id']}/issue", headers=ORIGIN).status_code == 200
    copy = c.post(f"{BASE}/{inv['id']}/duplicate", headers=ORIGIN).json()
    assert copy["status"] == "draft" and copy["total"] == "2000.00" and copy["quotation"] is None
    empty = c.post(BASE, json={"title": "Empty", "client_id": cl}, headers=ORIGIN).json()
    assert c.post(f"{BASE}/{empty['id']}/issue", headers=ORIGIN).json()["detail"]["code"] == "empty_invoice"
    assert c.delete(f"{BASE}/{empty['id']}", headers=ORIGIN).status_code == 204
    assert c.post(BASE, json={"title": "Bad", "client_id": cl, "issue_date": "2026-12-10", "due_date": "2026-12-01"}, headers=ORIGIN).json()["detail"]["code"] == "due_before_issue"
    # an old unpaid invoice is overdue
    old = c.post(BASE, json={"title": "Old", "client_id": cl, "currency": "EGP", "issue_date": "2026-01-01", "due_date": "2026-01-08",
                             "items": [{"name": "Fix", "unit_price": "500"}]}, headers=ORIGIN).json()
    c.post(f"{BASE}/{old['id']}/issue", headers=ORIGIN)
    page = c.get(BASE).json()
    assert page["owed"] == {"EGP": "2500.00"} and page["overdue"] == {"EGP": "500.00"}
    codes = lambda **p: [x["code"] for x in c.get(BASE, params=p).json()["items"]]  # noqa: E731
    assert codes(status="overdue") == [old["code"]] and codes(status="unpaid") == [old["code"], inv["code"]]
    assert codes(status="draft") == [copy["code"]] and codes(q="january") == [copy["code"], inv["code"]] and codes(q=old["code"]) == [old["code"]]
    assert c.get(f"{BASE}/{old['id']}").json()["is_overdue"] is True
    cancelled = c.post(f"{BASE}/{old['id']}/cancel", headers=ORIGIN).json()
    assert cancelled["status"] == "cancelled" and cancelled["is_overdue"] is False
    assert c.post(f"{BASE}/{old['id']}/cancel", headers=ORIGIN).json()["detail"]["code"] == "already_cancelled"
    assert c.get(BASE).json()["overdue"] == {}
