"""Phase 13.2: messages to leads and clients by each employee's job — written by the AI, sent only with an approval
(the CEO's on the message or on the approvals page, or a standing one in auto mode within a daily limit)."""

import json
import threading
from datetime import date, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core import messaging as mg
from app.core.approvals import get_controls
from app.core.config import Settings
from app.main import create_app
from app.models import (Agent, AgentTask, AIRun, ApprovalRequest, AuditLog, Client, DoNotContact, EmailMessage, Invoice, Lead,
                        LeadActivity, LeadFinding, OutboundMessage)
from app.api.v1 import messages as api
from tests.conftest import needs_db, temp_database
from tests.test_email import SMTP_PASS, SMTP_USER, FakeSMTP, smtp_port  # noqa: F401

pytestmark = needs_db
CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
KEY = "freellmapi-test-key-1234567890"
M = "/api/v1/messages"


class Model(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        Model.seen.append(body)
        rep = {"subject": "موقع لمطعم الأمل", "body": "أهلاً أستاذ أحمد،\n\nلاحظنا إن مطعمكم ملوش موقع. نقدر نعمل لكم موقع بسيط.\n\nليلى — PrimeBitWeb",
               "assumptions": ["الاسم من البيانات"], "questions": []}
        raw = json.dumps({"model": "m", "choices": [{"message": {"role": "assistant", "content": json.dumps(rep, ensure_ascii=False)}, "finish_reason": "stop"}],
                          "usage": {"prompt_tokens": 300, "completion_tokens": 120, "total_tokens": 420}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture(scope="module")
def model():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    srv.shutdown()


@pytest.fixture(scope="module")
def url():
    with temp_database("test_messages") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


@pytest.fixture
def env(url, model, smtp_port, monkeypatch):
    s = Settings(app_env="test", database_url=url, workflow_worker=False, ai_provider="freellmapi", ai_base_url=model, ai_api_key=KEY,
                 ai_model="auto", smtp_host="127.0.0.1", smtp_port=smtp_port, smtp_security="none", smtp_username=SMTP_USER,
                 smtp_password=SMTP_PASS, smtp_timeout_seconds=3, company_email="office@primebitweb.test",
                 intake_key="k" * 20, intake_public_url="https://pc.example.ts.net:8443/intake", company_payment_info="InstaPay: primebitweb@instapay")
    monkeypatch.setattr(api.mg, "kick", lambda e, st: None)
    eng = create_engine(url)
    with Session(eng) as db:
        for m in (OutboundMessage, EmailMessage, ApprovalRequest, AgentTask, AIRun, LeadActivity, LeadFinding, Lead, DoNotContact, Invoice, Client):
            db.execute(delete(m))
        db.execute(update(Agent).where(Agent.key.in_(("sales-manager", "finance-admin", "support-specialist", "project-manager")))
                   .values(status="active", messaging=None, permissions=["company.read", "drafts.create"]))
        c = get_controls(db)
        c.emergency_stop, c.ai_paused, c.emergency_reason = False, False, None
        db.commit()
        FakeSMTP.received.clear()
        FakeSMTP.rcpts.clear()
        FakeSMTP.refuse_rcpt = False
        yield {"db": db, "s": s, "eng": eng}
    eng.dispose()


def client(s, who=CEO):
    c = TestClient(create_app(s))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def lead(db, email="owner@amal.example", name="مطعم الأمل"):
    x = Lead(name=name, contact_name="أحمد", email=email, source="public_data", stage="new", industry="Restaurants & cafés",
             score_reasons=[{"factor": "No website of its own", "points": 40, "basis": "verified"}])
    db.add(x)
    db.flush()
    db.add(LeadFinding(lead_id=x.id, area="business", basis="verified", statement="المطعم ملوش موقع، عنده صفحة فيسبوك بس",
                       source_url="https://www.facebook.com/amal"))
    db.commit()
    return x


def run(e):
    return mg.process_queue(e["eng"], e["s"])


def test_off_by_default_and_settings(env):
    c = client(env["s"])
    x = lead(env["db"])
    assert c.post(M, json={"kind": "outreach", "lead_id": str(x.id)}, headers=ORIGIN).json()["detail"]["code"] == "agent_cannot_send"
    v = client(env["s"], VIEWER)
    assert v.put("/api/v1/agents/sales-manager/messaging", json={"mode": "approval"}, headers=ORIGIN).status_code == 403
    assert c.put("/api/v1/agents/wordpress-developer/messaging", json={"mode": "approval"}, headers=ORIGIN).json()["detail"]["code"] == "agent_has_no_messages"
    assert c.put("/api/v1/agents/sales-manager/messaging", json={"mode": "auto"}, headers=ORIGIN).json()["detail"]["code"] == "confirm_required"
    r = c.put("/api/v1/agents/sales-manager/messaging", json={"mode": "approval", "daily_limit": 10}, headers=ORIGIN).json()
    assert r["mode"] == "approval" and r["kinds"] == ["outreach", "follow_up"] and r["email_configured"] is True
    env["db"].expire_all()
    assert "email.send" in env["db"].scalar(select(Agent).where(Agent.key == "sales-manager")).permissions
    c.put("/api/v1/agents/sales-manager/messaging", json={"mode": "off"}, headers=ORIGIN)
    env["db"].expire_all()
    assert "email.send" not in env["db"].scalar(select(Agent).where(Agent.key == "sales-manager")).permissions
    assert env["db"].scalar(select(AuditLog).where(AuditLog.action == "agent.messaging_changed")) is not None


def test_outreach_with_approval_edit_and_follow_up(env):
    db, s = env["db"], env["s"]
    c = client(s)
    c.put("/api/v1/agents/sales-manager/messaging", json={"mode": "approval"}, headers=ORIGIN)
    x = lead(db)
    m = c.post(M, json={"kind": "outreach", "lead_id": str(x.id)}, headers=ORIGIN).json()
    assert m["status"] == "queued" and m["agent"]["key"] == "sales-manager" and m["to_email"] == "owner@amal.example"
    assert c.post(M, json={"kind": "outreach", "lead_id": str(x.id)}, headers=ORIGIN).json()["detail"]["code"] == "message_in_progress"
    Model.seen.clear()
    assert run(env) == 1
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "المطعم ملوش موقع" in prompt and "services" in prompt and "office@primebitweb.test" in prompt
    m = c.get(f"{M}/{m['id']}").json()
    assert m["status"] == "pending_approval" and m["subject"] == "موقع لمطعم الأمل" and m["approval"]["status"] == "pending"
    r = db.get(ApprovalRequest, m["approval"]["id"])
    assert r.action == "email.send" and r.requested_by_agent_id is not None and r.related_type == "message"
    assert not FakeSMTP.received                                         # nothing sent without approval
    # the CEO edits the subject and sends: the edited text gets its own approval
    sent = c.post(f"{M}/{m['id']}/send", json={"subject": "موقع إلكتروني لمطعم الأمل"}, headers=ORIGIN).json()
    assert sent["status"] == "sent" and sent["approval"]["id"] != m["approval"]["id"] and sent["approval"]["status"] == "executed"
    db.expire_all()
    assert db.get(ApprovalRequest, m["approval"]["id"]).status == "cancelled"
    mail = FakeSMTP.received[-1]
    text = mail.get_payload(decode=True).decode() if not mail.is_multipart() else mail.get_payload(0).get_payload(decode=True).decode()
    assert mail["Subject"] and "office@primebitweb.test" in mail["Reply-To"] and "«إلغاء»" in text
    assert "https://pc.example.ts.net:8443/intake/unsubscribe?t=" in text
    x = db.get(Lead, x.id)
    assert x.stage == "contacted" and x.next_follow_up_at is not None
    assert db.scalar(select(LeadActivity).where(LeadActivity.lead_id == x.id, LeadActivity.kind == "email")) is not None
    assert db.scalar(select(EmailMessage).where(EmailMessage.kind == "message")).status == "sent"
    ref = db.scalar(select(OutboundMessage).where(OutboundMessage.lead_id == x.id)).email_ref   # Phase 15.2: replies point to it
    assert ref == mail["Message-ID"] and ref.startswith("<")
    # a second first message is refused; a follow-up is fine and goes through the approvals page
    assert c.post(M, json={"kind": "outreach", "lead_id": str(x.id)}, headers=ORIGIN).json()["detail"]["code"] == "already_contacted"
    f = c.post(M, json={"kind": "follow_up", "lead_id": str(x.id)}, headers=ORIGIN).json()
    run(env)
    f = c.get(f"{M}/{f['id']}").json()
    assert "previous_messages" in Model.seen[-1]["messages"][-1]["content"]
    assert c.post(f"/api/v1/approvals/{f['approval']['id']}/approve", json={}, headers=ORIGIN).status_code == 200
    assert c.get(f"{M}/{f['id']}").json()["status"] == "sent" and len(FakeSMTP.received) == 2


def test_auto_payment_reminders_within_the_daily_limit(env):
    db, s = env["db"], env["s"]
    c = client(s)
    c.put("/api/v1/agents/finance-admin/messaging", json={"mode": "auto", "daily_limit": 1, "confirm_auto": True}, headers=ORIGIN)

    def inv(email, paid="0"):
        i = Invoice(title="SEO plan", status="issued", customer_name="Nile Shop", customer_email=email, currency="EGP", language="ar",
                    issue_date=date.today() - timedelta(days=30), due_date=date.today() - timedelta(days=5), discount_type="none",
                    discount_value=0, tax_rate=0, subtotal=Decimal(6500), discount_amount=0, tax_amount=0, total=Decimal(6500), amount_paid=Decimal(paid))
        db.add(i)
        db.commit()
        return i

    a, b, paid = inv("pay@nile.example"), inv("pay2@nile.example"), inv("x@nile.example", "6500")
    assert c.post(M, json={"kind": "payment_reminder", "invoice_id": str(paid.id)}, headers=ORIGIN).json()["detail"]["code"] == "invoice_paid"
    m1 = c.post(M, json={"kind": "payment_reminder", "invoice_id": str(a.id)}, headers=ORIGIN).json()
    m2 = c.post(M, json={"kind": "payment_reminder", "invoice_id": str(b.id)}, headers=ORIGIN).json()
    run(env)
    p = Model.seen[-1]["messages"][-1]["content"]
    assert "InstaPay" in p and '"days_overdue":5' in p
    m1, m2 = c.get(f"{M}/{m1['id']}").json(), c.get(f"{M}/{m2['id']}").json()
    assert m1["status"] == "sent" and m1["auto"] is True and m1["approval"]["status"] == "executed" and "Standing approval" in m1["approval"]["note"]
    assert m2["status"] == "pending_approval" and m2["auto"] is False             # over the daily limit: waits for the CEO
    assert "«إلغاء»" not in FakeSMTP.received[-1].get_payload(decode=True).decode()   # no opt-out line on a reminder
    # during the emergency stop nothing is sent automatically (the draft waits for the CEO)
    i3 = inv("pay3@nile.example")
    mona = db.scalar(select(Agent).where(Agent.key == "finance-admin"))
    mona.messaging = {**mona.messaging, "daily_limit": 5}
    db.commit()
    m3 = c.post(M, json={"kind": "payment_reminder", "invoice_id": str(i3.id)}, headers=ORIGIN).json()
    row = db.get(OutboundMessage, m3["id"])
    row.subject, row.body, row.status = "تذكير", "أهلاً، نفكّر حضرتك بالفاتورة. شكرًا لحضرتك.", "drafting"
    ctl = get_controls(db)
    ctl.emergency_stop, ctl.emergency_reason = True, "test"
    db.commit()
    mg.ask_approval(db, s, row, mona)
    assert c.get(f"{M}/{m3['id']}").json()["status"] == "pending_approval" and len(FakeSMTP.received) == 1
    ctl = get_controls(db)
    ctl.emergency_stop, ctl.emergency_reason = False, None
    db.commit()


def test_do_not_contact_unsubscribe_failures_and_reject(env):
    db, s = env["db"], env["s"]
    c = client(s)
    c.put("/api/v1/agents/sales-manager/messaging", json={"mode": "approval"}, headers=ORIGIN)
    blocked = lead(db, "no@blocked.example", "ممنوع")
    db.add(DoNotContact(kind="email", value="no@blocked.example", reason="asked"))
    db.commit()
    assert c.post(M, json={"kind": "outreach", "lead_id": str(blocked.id)}, headers=ORIGIN).json()["detail"]["code"] == "do_not_contact"
    x = lead(db, "owner2@cafe.example", "كافيه")
    m = c.post(M, json={"kind": "outreach", "lead_id": str(x.id)}, headers=ORIGIN).json()
    run(env)
    # the mail server refuses: the message waits, the approval stays usable, then it goes out
    FakeSMTP.refuse_rcpt = True
    r = c.post(f"{M}/{m['id']}/send", json={}, headers=ORIGIN)
    assert r.status_code == 502 and c.get(f"{M}/{m['id']}").json()["status"] == "send_failed"
    assert c.get(f"{M}/{m['id']}").json()["approval"]["status"] == "approved"
    FakeSMTP.refuse_rcpt = False
    assert c.post(f"{M}/{m['id']}/send", json={}, headers=ORIGIN).json()["status"] == "sent"
    # the opt-out link puts the address on the do-not-contact list (public endpoint) and stops open messages to it
    token = db.get(OutboundMessage, m["id"]).unsubscribe_token
    f = c.post(M, json={"kind": "follow_up", "lead_id": str(x.id)}, headers=ORIGIN).json()
    pub = TestClient(create_app(s))
    page = pub.get(f"/api/v1/intake/unsubscribe?t={token}")
    assert page.status_code == 200 and "Done" in page.text and pub.get("/api/v1/intake/unsubscribe?t=nope").status_code == 404
    assert db.scalar(select(DoNotContact).where(DoNotContact.value == "owner2@cafe.example")) is not None
    assert c.get(f"{M}/{f['id']}").json()["status"] == "cancelled"
    # reject
    y = lead(db, "owner3@shop.example", "محل")
    m = c.post(M, json={"kind": "outreach", "lead_id": str(y.id)}, headers=ORIGIN).json()
    run(env)
    v = client(s, VIEWER)
    assert v.post(f"{M}/{m['id']}/send", json={}, headers=ORIGIN).status_code == 403
    r = c.post(f"{M}/{m['id']}/reject", json={"note": "مش وقته"}, headers=ORIGIN).json()
    assert r["status"] == "rejected" and r["approval"]["status"] == "rejected"
    # support replies need what the client asked
    cl = Client(name="Nile Shop", email="owner@nile.example", preferred_language="en")
    db.add(cl)
    db.commit()
    c.put("/api/v1/agents/support-specialist/messaging", json={"mode": "approval"}, headers=ORIGIN)
    assert c.post(M, json={"kind": "support_reply", "client_id": str(cl.id)}, headers=ORIGIN).json()["detail"]["code"] == "instructions_required"
    sr = c.post(M, json={"kind": "support_reply", "client_id": str(cl.id), "instructions": "The checkout page shows an error"}, headers=ORIGIN).json()
    assert sr["language"] == "en" and sr["agent"]["key"] == "support-specialist"


def test_bulk_first_messages(env):
    db, s = env["db"], env["s"]
    c = client(s)
    c.put("/api/v1/agents/sales-manager/messaging", json={"mode": "approval"}, headers=ORIGIN)
    a, b = lead(db, "a@one.example", "واحد"), lead(db, "b@two.example", "اتنين")
    nomail = Lead(name="من غير إيميل", source="public_data", stage="new")
    db.add(nomail)
    db.add(DoNotContact(kind="email", value="b@two.example", reason="asked"))
    db.commit()
    r = c.post(f"{M}/bulk", json={"lead_ids": [str(a.id), str(b.id), str(nomail.id)]}, headers=ORIGIN).json()
    assert r["queued"] == 1 and {x["reason"] for x in r["skipped"]} == {"do_not_contact", "no_email"}
    assert run(env) == 1 and c.get(M, params={"status": "pending_approval"}).json()[0]["to_email"] == "a@one.example"


# ---------- Phase 15.1: WhatsApp, written by the employee, sent by the CEO himself ----------

def wa_lead(db, phone="+201001234567", name="صيدلية النور", email=None):
    x = Lead(name=name, contact_name="محمد", phone=phone, email=email, source="public_data", stage="new", industry="Clinics & pharmacies")
    db.add(x)
    db.commit()
    return x


def test_whatsapp_written_then_sent_by_the_ceo(env):
    db, s = env["db"], env["s"]
    c = client(s)
    x = wa_lead(db)   # sales-manager's email sending is off: WhatsApp is only written, so it is allowed
    m = c.post(M, json={"kind": "outreach", "lead_id": str(x.id), "channel": "whatsapp"}, headers=ORIGIN).json()
    assert m["channel"] == "whatsapp" and m["to_phone"] == "+201001234567" and m["to_email"] is None and m["status"] == "queued"
    Model.seen.clear()
    assert run(env) == 1
    prompt = Model.seen[-1]["messages"][-1]["content"]
    assert "WhatsApp" in prompt and "+201001234567" in prompt
    m = c.get(f"{M}/{m['id']}").json()
    assert m["status"] == "ready" and m["subject"] is None and m["approval"] is None and m["body"].startswith("أهلاً")
    assert m["whatsapp_url"].startswith("https://wa.me/201001234567?text=") and "%D8%A5%D9%84%D8%BA%D8%A7%D8%A1" in m["whatsapp_url"]  # «إلغاء»
    assert "«إلغاء»" in m["whatsapp_footer"]
    assert not FakeSMTP.received and db.scalar(select(ApprovalRequest)) is None          # the system sends nothing
    from app.models import Notification
    assert db.scalar(select(Notification).where(Notification.type == "message.ready")).link == f"/messages/{m['id']}"
    # a second first message waits for this one; the email "send" does not apply to WhatsApp; a viewer can't mark it
    assert c.post(M, json={"kind": "outreach", "lead_id": str(x.id), "channel": "whatsapp"}, headers=ORIGIN).json()["detail"]["code"] == "message_in_progress"
    assert c.post(f"{M}/{m['id']}/send", json={}, headers=ORIGIN).json()["detail"]["code"] == "message_not_waiting"
    assert client(s, VIEWER).post(f"{M}/{m['id']}/whatsapp-sent", json={}, headers=ORIGIN).status_code == 403
    done = c.post(f"{M}/{m['id']}/whatsapp-sent", json={"body": "أهلاً أستاذ محمد، معاك ليلى من PrimeBitWeb. نقدر نساعدكم في موقع؟"},
                  headers=ORIGIN).json()
    assert done["status"] == "sent" and done["sent_at"] and done["whatsapp_url"] is None and done["body"].startswith("أهلاً أستاذ محمد")
    db.expire_all()
    x = db.get(Lead, x.id)
    assert x.stage == "contacted" and x.next_follow_up_note == "تابع رسالة الواتساب"
    assert db.scalar(select(LeadActivity).where(LeadActivity.lead_id == x.id, LeadActivity.kind == "whatsapp")) is not None
    log = db.scalar(select(AuditLog).where(AuditLog.action == "message.sent").order_by(AuditLog.occurred_at.desc()).limit(1))
    assert log.details["channel"] == "whatsapp" and log.details["edited"] is True
    assert c.post(f"{M}/{m['id']}/whatsapp-sent", json={}, headers=ORIGIN).json()["detail"]["code"] == "message_not_waiting"
    rep = c.get("/api/v1/reports/leads").json()["messages"]
    assert rep["by_channel"]["whatsapp"] == 1 and rep["whatsapp_to_send"] == 0
    # the next one is a follow-up, and it reads the earlier message
    f = c.post(M, json={"kind": "follow_up", "lead_id": str(x.id), "channel": "whatsapp"}, headers=ORIGIN).json()
    run(env)
    assert "أهلاً أستاذ محمد" in Model.seen[-1]["messages"][-1]["content"]
    assert c.get("/api/v1/reports/leads").json()["messages"]["whatsapp_to_send"] == 1
    assert c.post(f"{M}/{f['id']}/reject", json={"note": "مش دلوقتي"}, headers=ORIGIN).json()["status"] == "rejected"


def test_whatsapp_numbers_and_do_not_contact(env):
    db, s = env["db"], env["s"]
    c = client(s)
    land, none_, dnc, ok = wa_lead(db, "+20502345678", "أرضي"), wa_lead(db, None, "من غير رقم"), wa_lead(db, "+201112223334", "ممنوع"), wa_lead(db, "+966501234567", "سعودي")
    db.add(DoNotContact(kind="phone", value="+201112223334", reason="asked"))
    db.commit()
    r = c.post(f"{M}/bulk", json={"lead_ids": [str(i.id) for i in (land, none_, dnc, ok)], "channel": "whatsapp"}, headers=ORIGIN).json()
    assert r["queued"] == 1 and {x["name"]: x["reason"] for x in r["skipped"]} == {"أرضي": "not_mobile", "من غير رقم": "no_phone", "ممنوع": "do_not_contact"}
    run(env)
    m = c.get(M, params={"status": "ready", "channel": "whatsapp"}).json()
    assert len(m) == 1 and m[0]["to_phone"] == "+966501234567"
    # added to do-not-contact after it was written: marking it sent is refused and it is cancelled
    db.add(DoNotContact(kind="phone", value="+966501234567", reason="replied stop"))
    db.commit()
    assert c.post(f"{M}/{m[0]['id']}/whatsapp-sent", json={}, headers=ORIGIN).json()["detail"]["code"] == "do_not_contact"
    assert c.get(f"{M}/{m[0]['id']}").json()["status"] == "cancelled"
    # an invoice reminder on WhatsApp goes to the customer's mobile
    inv = Invoice(title="موقع", customer_name="النور", customer_phone="+201001234567", currency="EGP", issue_date=date.today() - timedelta(days=20),
                  due_date=date.today() - timedelta(days=5), status="issued", total=Decimal("1000"), subtotal=Decimal("1000"))
    db.add(inv)
    db.commit()
    p = c.post(M, json={"kind": "payment_reminder", "invoice_id": str(inv.id), "channel": "whatsapp"}, headers=ORIGIN).json()
    assert p["to_phone"] == "+201001234567" and p["agent"]["key"] == "finance-admin"
    run(env)
    p = c.get(f"{M}/{p['id']}").json()
    assert p["status"] == "ready" and "%C2%AB" not in p["whatsapp_url"]          # no opt-out line on a payment reminder


# ---------- Phase 15.3: scheduled follow-ups ----------

from datetime import datetime, timezone  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from app.models import Notification  # noqa: E402

SUNDAY_10 = datetime(2027, 1, 3, 10, 0, tzinfo=ZoneInfo("Africa/Cairo"))
FRIDAY_10 = datetime(2027, 1, 8, 10, 0, tzinfo=ZoneInfo("Africa/Cairo"))


def contacted(db, name, *, email=None, phone=None, channel="email", follow_ups=0, with_message=True, stage="contacted"):
    x = Lead(name=name, email=email, phone=phone, source="public_data", stage=stage, next_follow_up_at=datetime(2027, 1, 1, tzinfo=timezone.utc))
    db.add(x)
    db.flush()
    agent = db.scalar(select(Agent).where(Agent.key == "sales-manager"))
    if with_message:
        for i, kind in enumerate(["outreach"] + ["follow_up"] * follow_ups):
            db.add(OutboundMessage(kind=kind, channel=channel, status="sent", to_email=email if channel == "email" else None,
                                   to_phone=phone if channel == "whatsapp" else None, lead_id=x.id, agent_id=agent.id, body="أهلاً",
                                   sent_at=datetime(2026, 12, 20 + i, tzinfo=timezone.utc)))
    db.commit()
    return x


def test_scheduled_follow_ups(env):
    db, s = env["db"], env["s"]
    c = client(s)
    assert client(s, VIEWER).put("/api/v1/agents/sales-manager/follow-ups", json={"on": True}, headers=ORIGIN).status_code == 403
    assert c.put("/api/v1/agents/finance-admin/follow-ups", json={"on": True}, headers=ORIGIN).json()["detail"]["code"] == "agent_has_no_follow_ups"
    # off by default: nothing is asked for
    a = contacted(db, "بريد", email="a@mail.example")
    assert mg.schedule_follow_ups(db, s, SUNDAY_10)["queued"] == []
    c.put("/api/v1/agents/sales-manager/messaging", json={"mode": "approval"}, headers=ORIGIN)
    r = c.put("/api/v1/agents/sales-manager/follow-ups", json={"on": True, "after_days": 3, "max": 2}, headers=ORIGIN).json()
    assert r["mode"] == "approval" and r["follow_ups"]["on"] and r["follow_ups"]["after_days"] == 3 and r["follow_ups"]["due_now"] == 1
    # turning email sending off and on keeps the follow-up setting
    c.put("/api/v1/agents/sales-manager/messaging", json={"mode": "off"}, headers=ORIGIN)
    assert c.get("/api/v1/agents/sales-manager/messaging").json()["follow_ups"]["on"] is True
    wa = contacted(db, "واتساب", phone="+201001234567", channel="whatsapp")
    by_hand = contacted(db, "بالتليفون", email="h@mail.example", with_message=False)
    replied = contacted(db, "ردّ", email="r@mail.example", stage="responded")
    done = contacted(db, "خلاص", email="d@mail.example", follow_ups=2)
    # email sending is off: the email one waits; WhatsApp is written; the one with 2 follow-ups goes to the CEO
    out = mg.schedule_follow_ups(db, s, SUNDAY_10)
    assert len(out["queued"]) == 1 and out["skipped"] == {"agent_cannot_send": 1} and out["no_reply"] == 1
    m = db.scalar(select(OutboundMessage).where(OutboundMessage.lead_id == wa.id, OutboundMessage.kind == "follow_up"))
    assert m.scheduled and m.channel == "whatsapp" and m.status == "queued"
    assert db.get(Lead, done.id).next_follow_up_at == SUNDAY_10 and "اتصل" in db.get(Lead, done.id).next_follow_up_note
    n = db.scalar(select(Notification).where(Notification.type == "lead.no_reply"))
    assert n.link == f"/leads/{done.id}"
    for x in (by_hand, replied):
        assert db.scalar(select(OutboundMessage).where(OutboundMessage.lead_id == x.id, OutboundMessage.kind == "follow_up")) is None
    # email on: the email follow-up is asked for; nothing twice; nothing on Friday
    c.put("/api/v1/agents/sales-manager/messaging", json={"mode": "approval"}, headers=ORIGIN)
    assert mg.schedule_follow_ups(db, s, FRIDAY_10)["queued"] == []
    out = mg.schedule_follow_ups(db, s, SUNDAY_10)
    assert len(out["queued"]) == 1 and out["no_reply"] == 0
    assert mg.schedule_follow_ups(db, s, SUNDAY_10)["queued"] == []
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.type == "lead.no_reply")) == 1
    f = db.scalar(select(OutboundMessage).where(OutboundMessage.lead_id == a.id, OutboundMessage.kind == "follow_up"))
    assert f.scheduled and f.channel == "email"
    assert any(l.details.get("scheduled") for l in db.scalars(select(AuditLog).where(AuditLog.action == "message.requested")))
    # it is written and sent the usual way; the next date follows the setting (3 days)
    run(env)
    api_m = c.get(f"{M}/{f.id}").json()
    assert api_m["scheduled"] and api_m["status"] == "pending_approval"
    assert c.post(f"{M}/{f.id}/send", json={}, headers=ORIGIN).json()["status"] == "sent"
    db.expire_all()
    lead = db.get(Lead, a.id)
    left = lead.next_follow_up_at - datetime.now(timezone.utc)
    assert 2.9 < left.total_seconds() / 86400 < 3.1 and "لوحدها" in lead.next_follow_up_note
    assert c.put("/api/v1/agents/sales-manager/follow-ups", json={"on": False}, headers=ORIGIN).json()["follow_ups"]["on"] is False
    assert db.scalar(select(AuditLog).where(AuditLog.action == "agent.follow_ups_changed")) is not None


def test_follow_up_window_setting():
    s = Settings(app_env="test", follow_up_days="Sun, Mon,tue,wed,thu,sat", follow_up_hours="8 - 20")
    assert s.follow_up_window == ((6, 0, 1, 2, 3, 5), 8, 20)
    assert mg.in_work_hours(s, datetime(2027, 1, 2, 7, 0, tzinfo=timezone.utc))          # Saturday 9:00 Cairo
    assert not mg.in_work_hours(s, datetime(2027, 1, 8, 7, 0, tzinfo=timezone.utc))      # Friday
    for bad in ({"follow_up_days": "someday"}, {"follow_up_hours": "18-9"}, {"follow_up_hours": "nine"}):
        with pytest.raises(ValueError):
            Settings(app_env="test", **bad)
