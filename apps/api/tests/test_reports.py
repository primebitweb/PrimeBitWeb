"""Phase 10.4: the financial report adds up real money, per currency, for the period."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import Client, Invoice, Lead, Payment, Quotation, Service, ServicePrice
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture(scope="module")
def url():
    with temp_database("test_reports") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


def client(url, who=CEO):
    c = TestClient(create_app(Settings(app_env="test", database_url=url)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def test_finance_report(url):
    eng = create_engine(url)
    with Session(eng) as db:
        for m in (Payment, Invoice, Quotation, Service, Lead, Client):
            db.execute(delete(m))
        biz = Service(name="Business site", category="website", pricing="fixed", includes=[])
        biz.prices = [ServicePrice(currency="SAR", amount=Decimal("5500")), ServicePrice(currency="EGP", amount=Decimal("25000"))]
        care = Service(name="Care", category="maintenance", pricing="monthly", includes=[])
        care.prices = [ServicePrice(currency="SAR", amount=Decimal("350"))]
        db.add_all([biz, care, Lead(name="HBR Clinics", currency="SAR", stage="qualified"), Client(name="Nile Shop", preferred_language="ar")])
        db.commit()
        svc = {s.name: str(s.id) for s in db.scalars(select(Service))}
        lead, cl = str(db.scalar(select(Lead.id))), str(db.scalar(select(Client.id)))
    c = client(url)
    post = lambda path, body=None: c.post(f"/api/v1{path}", json=body or {}, headers=ORIGIN).json()  # noqa: E731
    # an accepted SAR quotation (5,850), a rejected one, a draft
    q1 = post("/quotations", {"title": "HBR", "lead_id": lead, "items": [{"service_id": svc["Business site"]}, {"service_id": svc["Care"]}]})
    post(f"/quotations/{q1['id']}/status", {"status": "sent"})
    post(f"/quotations/{q1['id']}/status", {"status": "accepted"})
    q2 = post("/quotations", {"title": "Nile", "client_id": cl, "currency": "EGP", "items": [{"service_id": svc["Business site"]}]})
    post(f"/quotations/{q2['id']}/status", {"status": "sent"})
    post(f"/quotations/{q2['id']}/status", {"status": "rejected"})
    post("/quotations", {"title": "Draft", "client_id": cl, "items": [{"name": "x", "unit_price": 1}]})
    # 50% stage of the SAR quotation: issued, 1,000 paid by InstaPay
    i1 = post("/invoices/from-quotation", {"quotation_id": q1["id"], "percent": "50"})
    post(f"/invoices/{i1['id']}/issue")
    post(f"/invoices/{i1['id']}/payments", {"amount": "1000", "method": "instapay"})
    # an EGP invoice from last month, overdue, 500 paid in cash last month
    i2 = post("/invoices", {"title": "Fix", "client_id": cl, "currency": "EGP", "items": [{"name": "Fix", "unit_price": "3000"}]})
    post(f"/invoices/{i2['id']}/issue")
    last_month = (date.today().replace(day=1) - timedelta(days=1)).replace(day=10)
    post(f"/invoices/{i2['id']}/payments", {"amount": "500", "method": "cash"})
    with Session(eng) as db:
        db.execute(update(Invoice).where(Invoice.id == i2["id"]).values(issue_date=last_month, due_date=last_month + timedelta(days=7)))
        db.execute(update(Payment).where(Payment.amount == Decimal("500")).values(paid_on=last_month))
        db.commit()
    # a cancelled invoice and a draft don't count
    i3 = post("/invoices", {"title": "Oops", "client_id": cl, "currency": "EGP", "items": [{"name": "x", "unit_price": "999"}]})
    post(f"/invoices/{i3['id']}/issue")
    post(f"/invoices/{i3['id']}/cancel")
    post("/invoices", {"title": "Draft", "client_id": cl, "currency": "EGP", "items": [{"name": "x", "unit_price": "777"}]})

    r = c.get("/api/v1/reports/finance")
    assert r.status_code == 200, r.text
    rep = r.json()
    this_m, prev_m = date.today().strftime("%Y-%m"), last_month.strftime("%Y-%m")
    assert rep["period"]["to"] == date.today().isoformat() and len(rep["months"]) == 12 and rep["months"][-1] == this_m
    assert rep["currencies"] == ["EGP", "SAR"]
    assert rep["totals"]["SAR"] == {"collected": "1000.00", "invoiced": "2925.00", "owed": "1925.00", "overdue": "0.00"}
    egp = rep["totals"]["EGP"]
    assert (egp["collected"], egp["invoiced"], egp["owed"], egp["overdue"]) == ("500.00", "3000.00", "2500.00", "2500.00")
    assert rep["collected_by_month"] == {"SAR": {this_m: "1000.00"}, "EGP": {prev_m: "500.00"}}
    assert rep["invoiced_by_month"]["EGP"] == {prev_m: "3000.00"}
    who = rep["owed_by_customer"]
    assert [(w["name"], w["currency"], w["owed"]) for w in who] == [("Nile Shop", "EGP", "2500.00"), ("HBR Clinics", "SAR", "1925.00")]
    assert who[0]["kind"] == "client" and who[0]["overdue"] == "2500.00" and who[1]["kind"] == "lead" and who[1]["overdue"] == "0.00"
    qs = rep["quotations"]
    assert qs["written"] == 3 and qs["by_status"]["accepted"] == 1 and qs["by_status"]["rejected"] == 1 and qs["by_status"]["draft"] == 1
    assert qs["win_rate"] == 50 and qs["accepted_value"] == {"SAR": "5850.00"}
    assert [(s["name"], s["amount"]) for s in rep["top_services"]] == [("Business site", "5500.00"), ("Care", "350.00")]
    assert rep["top_services"][0]["code"].startswith("SRV-")
    assert {(m["method"], m["currency"], m["amount"]) for m in rep["payment_methods"]} == {("instapay", "SAR", "1000.00"), ("cash", "EGP", "500.00")}
    # a period of this month only
    first = date.today().replace(day=1).isoformat()
    rep2 = c.get("/api/v1/reports/finance", params={"from": first}).json()
    assert rep2["months"] == [this_m] and "EGP" not in rep2["collected_by_month"] and rep2["totals"]["EGP"]["owed"] == "2500.00"
    assert c.get("/api/v1/reports/finance", params={"from": "2026-12-10", "to": "2026-12-01"}).json()["detail"]["code"] == "period_invalid"
    assert c.get("/api/v1/reports/finance", params={"from": "2020-01-01", "to": "2026-01-01"}).json()["detail"]["code"] == "period_too_long"
    assert client(url, VIEWER).get("/api/v1/reports/finance").status_code == 200
    eng.dispose()
