"""Phase 11.3: quotations and invoices to clients by email — only after confirming, with the document in the email."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings
from app.main import create_app
from app.models import AuditLog, Client, EmailMessage, Invoice, Lead, Payment, Quotation, Service, ServicePrice, SystemControl
from tests.conftest import needs_db, temp_database
from tests.test_email import SMTP_PASS, SMTP_USER, FakeSMTP, smtp_port  # noqa: F401  (fixture)

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture(scope="module")
def url():
    with temp_database("test_document_email") as u:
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
        for m in (EmailMessage, Payment, Invoice, Quotation, Service, Lead, Client):
            s.execute(delete(m))
        s.execute(update(SystemControl).values(emergency_stop=False, emergency_reason=None))
        biz = Service(name="Business site", name_ar="باقة الأعمال", category="website", pricing="fixed", includes=["10 صفحات"])
        biz.prices = [ServicePrice(currency="SAR", amount=Decimal("5500"))]
        care = Service(name="Care", name_ar="العناية", category="maintenance", pricing="monthly", includes=[])
        care.prices = [ServicePrice(currency="SAR", amount=Decimal("350"))]
        s.add_all([biz, care, Lead(name="عيادات حبر", contact_name="د. فاطمة", email="fatma@hbr.example", currency="SAR", stage="qualified")])
        s.commit()
        FakeSMTP.received.clear()
        FakeSMTP.rcpts.clear()
        FakeSMTP.refuse_rcpt = False
        yield s
    eng.dispose()


def client(url, port, who=CEO, **kw):
    v = dict(app_env="test", database_url=url, smtp_host="127.0.0.1", smtp_port=port, smtp_security="none", smtp_username=SMTP_USER,
             smtp_password=SMTP_PASS, smtp_timeout_seconds=3, workflow_worker=False, company_email="ahmed@primebitweb.example",
             company_payment_info="InstaPay: primebitweb@instapay")
    v.update(kw)
    c = TestClient(create_app(Settings(**v)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def quotation(c, db):
    svc = [str(x) for x in db.scalars(select(Service.id).order_by(Service.name))]
    lead = str(db.scalar(select(Lead.id)))
    return c.post("/api/v1/quotations", json={"title": "موقع حجز", "lead_id": lead, "items": [{"service_id": x} for x in svc]}, headers=ORIGIN).json()


def test_quotation_by_email(url, smtp_port, db):  # noqa: F811
    c = client(url, smtp_port)
    q = quotation(c, db)
    base = f"/api/v1/quotations/{q['id']}"
    d = c.get(f"{base}/email-draft").json()
    assert d["to"] == "fatma@hbr.example" and d["subject"] == f"عرض سعر {q['code']}: موقع حجز — PrimeBitWeb"
    assert d["message"].startswith("أهلًا د. فاطمة،") and "Ahmed Nabil" in d["message"] and d["copy_to"] == CEO[0]
    assert 'dir="rtl"' in d["html"] and "باقة الأعمال" in d["html"] and "5,850 SAR" in d["html"] and "ثم" in d["html"]
    assert d["reply_to"] == "ahmed@primebitweb.example" and d["configured"] is True
    body = {"to": "Fatma@HBR.example", "cc": ["office@hbr.example"], "subject": d["subject"], "message": d["message"] + "\nملاحظة خاصة"}
    r = c.post(f"{base}/email", json=body, headers=ORIGIN)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "confirm_required" and not FakeSMTP.received
    r = c.post(f"{base}/email", json={**body, "confirm": True}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["sent"] == {"to": "fatma@hbr.example", "cc": ["office@hbr.example"], "copy_to": CEO[0]}
    assert res["quotation"]["status"] == "sent" and res["quotation"]["sent_at"]
    m = FakeSMTP.received[-1]
    assert m["To"] == "fatma@hbr.example" and m["Cc"] == "office@hbr.example" and m["Bcc"] is None
    assert m["Reply-To"] == "ahmed@primebitweb.example" and m["Auto-Submitted"] is None        # a personal business email
    assert sorted(FakeSMTP.rcpts[-1]) == sorted(["fatma@hbr.example", "office@hbr.example", CEO[0]])   # the copy went as Bcc
    html = next(p for p in m.walk() if p.get_content_type() == "text/html").get_payload(decode=True).decode()
    assert "ملاحظة خاصة" in html and "موقع حجز" in html and "الدفع على 3 مراحل" in html
    text = next(p for p in m.walk() if p.get_content_type() == "text/plain").get_payload(decode=True).decode()
    assert "• باقة الأعمال — 1 × 5,500 SAR = 5,500 SAR" in text and "الإجمالي: 5,850 SAR" in text
    det = c.get(base).json()
    assert det["emails"][0]["to"] == "fatma@hbr.example" and det["emails"][0]["status"] == "sent"
    acts = {a.action for a in db.scalars(select(AuditLog).where(AuditLog.entity_id == q["id"]))}
    assert {"quotation.emailed", "quotation.sent"} <= acts
    # sent again (a reminder): still sent
    assert c.post(f"{base}/email", json={**body, "cc": [], "copy_me": False, "confirm": True}, headers=ORIGIN).status_code == 200
    assert FakeSMTP.rcpts[-1] == ["fatma@hbr.example"]
    # accepted: not sent again
    c.post(f"{base}/status", json={"status": "accepted"}, headers=ORIGIN)
    assert c.post(f"{base}/email", json={**body, "confirm": True}, headers=ORIGIN).json()["detail"]["code"] == "status_not_allowed"


def test_failures_change_nothing(url, smtp_port, db):  # noqa: F811
    c = client(url, smtp_port)
    q = quotation(c, db)
    base = f"/api/v1/quotations/{q['id']}"
    body = {"to": "fatma@hbr.example", "subject": "Q", "message": "Hi", "confirm": True}
    r = client(url, smtp_port, smtp_password="wrong").post(f"{base}/email", json=body, headers=ORIGIN)
    assert r.status_code == 502 and r.json()["detail"]["code"] == "auth_failed"
    det = c.get(base).json()
    assert det["status"] == "draft" and det["emails"][0]["status"] == "failed" and det["emails"][0]["error_code"] == "auth_failed"
    db.execute(update(SystemControl).values(emergency_stop=True, emergency_reason="test"))
    db.commit()
    assert c.post(f"{base}/email", json=body, headers=ORIGIN).json()["detail"]["code"] == "emergency_stop"
    db.execute(update(SystemControl).values(emergency_stop=False, emergency_reason=None))
    db.commit()
    assert c.post(f"{base}/email", json={**body, "to": "not-an-email"}, headers=ORIGIN).status_code == 422
    assert c.post(f"{base}/email", json={**body, "cc": [f"x{i}@a.example" for i in range(6)]}, headers=ORIGIN).status_code == 422
    v = client(url, smtp_port, VIEWER)
    assert v.get(f"{base}/email-draft").status_code == 403 and v.post(f"{base}/email", json=body, headers=ORIGIN).status_code == 403
    empty = c.post("/api/v1/quotations", json={"title": "x", "lead_id": str(db.scalar(select(Lead.id)))}, headers=ORIGIN).json()
    assert c.get(f"/api/v1/quotations/{empty['id']}/email-draft").json()["detail"]["code"] == "empty_quotation"


def test_invoice_by_email(url, smtp_port, db):  # noqa: F811
    c = client(url, smtp_port)
    q = quotation(c, db)
    for st in ("sent", "accepted"):
        c.post(f"/api/v1/quotations/{q['id']}/status", json={"status": st}, headers=ORIGIN)
    inv = c.post("/api/v1/invoices/from-quotation", json={"quotation_id": q["id"], "percent": "50"}, headers=ORIGIN).json()
    base = f"/api/v1/invoices/{inv['id']}"
    assert c.get(f"{base}/email-draft").json()["detail"]["code"] == "not_issued"
    c.post(f"{base}/issue", headers=ORIGIN)
    c.post(f"{base}/payments", json={"amount": "925", "method": "instapay"}, headers=ORIGIN)
    d = c.get(f"{base}/email-draft").json()
    assert d["subject"] == f"فاتورة {inv['code']} — PrimeBitWeb" and "والمبلغ المستحق 2,000 SAR" in d["message"]
    assert "InstaPay: primebitweb@instapay" in d["html"] and "المتبقي" in d["html"] and "2,000 SAR" in d["html"]
    r = c.post(f"{base}/email", json={"to": d["to"], "subject": d["subject"], "message": d["message"], "confirm": True}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()["invoice"]["emails"][0]["status"] == "sent" and r.json()["invoice"]["status"] == "issued"
    from email.header import decode_header, make_header
    assert str(make_header(decode_header(FakeSMTP.received[-1]["Subject"]))) == d["subject"]
    assert db.scalar(select(AuditLog.action).where(AuditLog.entity_id == inv["id"], AuditLog.action == "invoice.emailed"))
