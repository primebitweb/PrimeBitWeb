"""Phase 15.2: reading the company inbox (read-only IMAP) for replies, «إلغاء» answers, auto-replies and bounces."""

import re
import socketserver
import threading
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core import inbox
from app.core.approvals import get_controls
from app.core.config import Settings
from app.main import create_app
from app.models import (Agent, AuditLog, DoNotContact, InboundEmail, Lead, LeadActivity, Notification, OutboundMessage)
from tests.conftest import needs_db, temp_database

pytestmark = needs_db
CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}


class Box:
    validity = 777
    mails: list[tuple[int, bytes]] = []
    commands: list[str] = []
    password = "app-password-1234"


class IMAP(socketserver.StreamRequestHandler):
    """Just enough IMAP4rev1 for imaplib: CAPABILITY, LOGIN, EXAMINE/SELECT, UID SEARCH, UID FETCH, LOGOUT."""

    def w(self, s: str | bytes) -> None:
        self.wfile.write((s.encode() if isinstance(s, str) else s) + b"\r\n")

    def handle(self):
        self.w("* OK fake IMAP ready")
        while True:
            line = self.rfile.readline().decode().strip()
            if not line:
                return
            tag, cmd, *rest = line.split(" ", 2)
            arg = rest[0] if rest else ""
            Box.commands.append(f"{cmd.upper()} {arg}")
            c = cmd.upper()
            if c == "CAPABILITY":
                self.w("* CAPABILITY IMAP4rev1 AUTH=PLAIN")
                self.w(f"{tag} OK done")
            elif c == "LOGIN":
                ok = arg.split(" ")[-1].strip('"') == Box.password
                self.w(f"{tag} OK signed in" if ok else f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials")
            elif c in ("EXAMINE", "SELECT"):
                self.w(f"* {len(Box.mails)} EXISTS")
                self.w(f"* OK [UIDVALIDITY {Box.validity}] ok")
                self.w(f"{tag} OK [READ-ONLY] done")
            elif c == "UID":
                sub, _, a = arg.partition(" ")
                if sub.upper() == "SEARCH":
                    m = re.match(r"UID (\d+):\*", a)
                    uids = [u for u, _ in Box.mails if not m or u >= int(m.group(1))]
                    if m and not uids and Box.mails:   # like real servers: n:* always includes the last message
                        uids = [Box.mails[-1][0]]
                    self.w("* SEARCH " + " ".join(map(str, uids)))
                    self.w(f"{tag} OK done")
                elif sub.upper() == "FETCH":
                    uid, _, what = a.partition(" ")
                    raw = dict(Box.mails)[int(uid)]
                    if "HEADER.FIELDS" in what:
                        head = raw.split(b"\r\n\r\n", 1)[0].decode()
                        names = re.search(r"\(([^()]*)\)\]", what).group(1).lower().split()
                        keep, cur = [], False
                        for ln in head.split("\r\n"):
                            if ln[:1] in (" ", "\t"):
                                if cur:
                                    keep.append(ln)
                                continue
                            cur = ln.split(":", 1)[0].lower() in names
                            if cur:
                                keep.append(ln)
                        data, label = ("\r\n".join(keep) + "\r\n\r\n").encode(), "BODY[HEADER.FIELDS (...)]"
                    else:
                        data, label = raw, "BODY[]<0>"
                    self.w(f"* 1 FETCH (UID {uid} {label} {{{len(data)}}}".encode())
                    self.wfile.write(data)
                    self.w(")")
                    self.w(f"{tag} OK done")
                else:
                    self.w(f"{tag} BAD no")
            elif c == "LOGOUT":
                self.w("* BYE")
                self.w(f"{tag} OK bye")
                return
            else:
                self.w(f"{tag} BAD unsupported")


@pytest.fixture(scope="module")
def imap_port():
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), IMAP)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


@pytest.fixture(scope="module")
def url():
    with temp_database("test_inbox") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


def settings(url, port, **kw):
    base = dict(app_env="test", database_url=url, workflow_worker=False, inbox_read=True, imap_host="127.0.0.1", imap_port=port,
                imap_security="none", smtp_host="127.0.0.1", smtp_username="office@primebitweb.test", smtp_password=Box.password,
                company_email="office@primebitweb.test")
    return Settings(**(base | kw))


@pytest.fixture
def env(url, imap_port):
    eng = create_engine(url)
    with Session(eng) as db:
        for m in (InboundEmail, OutboundMessage, LeadActivity, Lead, DoNotContact, Notification):
            db.execute(delete(m))
        c = get_controls(db)
        c.inbox_uidvalidity = c.inbox_last_uid = c.inbox_checked_at = c.inbox_error = None
        db.commit()
        Box.mails, Box.commands, Box.validity = [], [], 777
        yield {"db": db, "eng": eng, "s": settings(url, imap_port)}
    eng.dispose()


def mail(frm, subject, body, *, msgid, in_reply_to=None, extra="", ctype="text/plain; charset=utf-8", when=None):
    when = when or datetime.now(timezone.utc) - timedelta(hours=1)
    h = [f"From: {frm}", "To: office@primebitweb.test", f"Subject: {subject}", f"Date: {format_datetime(when)}", f"Message-ID: {msgid}",
         "MIME-Version: 1.0", f"Content-Type: {ctype}", "Content-Transfer-Encoding: 8bit"]
    if in_reply_to:
        h += [f"In-Reply-To: {in_reply_to}", f"References: {in_reply_to}"]
    if extra:
        h.append(extra)
    return ("\r\n".join(h) + "\r\n\r\n" + body.replace("\n", "\r\n")).encode()


def sent(db, lead, ref, kind="outreach"):
    m = OutboundMessage(kind=kind, channel="email", status="sent", to_email=lead.email, lead_id=lead.id, subject="موقع لمطعم الأمل",
                        body="أهلاً", sent_at=datetime.now(timezone.utc) - timedelta(days=2), email_ref=ref,
                        agent_id=db.scalar(select(Agent.id).where(Agent.key == "sales-manager")))
    db.add(m)
    db.flush()
    return m


def leads(db):
    out = {}
    for k, e in (("amal", "owner@amal.example"), ("nile", "b@nile.example"), ("away", "c@away.example"), ("gone", "d@gone.example")):
        x = Lead(name=k, email=e, source="public_data", stage="contacted" if k != "away" else "qualified")
        db.add(x)
        db.flush()
        out[k] = x
    return out


def client(s, who=CEO):
    c = TestClient(create_app(s))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def test_replies_opt_outs_auto_replies_and_bounces(env):
    db, s = env["db"], env["s"]
    L = leads(db)
    m1 = sent(db, L["amal"], "<m1@primebitweb.test>")
    sent(db, L["nile"], "<m2@primebitweb.test>")
    m4 = sent(db, L["gone"], "<m4@primebitweb.test>")
    follow = OutboundMessage(kind="follow_up", channel="email", status="queued", to_email="owner@amal.example", lead_id=L["amal"].id)
    nile_wait = OutboundMessage(kind="follow_up", channel="email", status="queued", to_email="b@nile.example", lead_id=L["nile"].id)
    db.add_all([follow, nile_wait])
    db.commit()
    reply = ("تمام، مهتمين جدًا. ممكن تبعتولنا الأسعار؟\n\nأحمد\n\n"
             "في الأحد، 2 يناير 2027 في 10:00 ص، ليلى <office@primebitweb.test> كتب:\n> أهلاً أستاذ أحمد\n> لو مش حابب توصلك رسايل، رد بكلمة «إلغاء»")
    bounce = ("--b1\r\nContent-Type: text/plain\r\n\r\nDelivery to d@gone.example failed: address not found.\r\n"
              "--b1\r\nContent-Type: text/rfc822-headers\r\n\r\nMessage-ID: <m4@primebitweb.test>\r\nTo: d@gone.example\r\n--b1--\r\n")
    Box.mails = [
        (1, mail("News <news@shop.example>", "Big sale", "50% off everything", msgid="<n1@shop.example>")),
        (2, mail("Ahmed <owner@amal.example>", "Re: موقع لمطعم الأمل", reply, msgid="<r1@amal.example>", in_reply_to="<m1@primebitweb.test>")),
        (3, mail("b@nile.example", "Re: hello", "«إلغاء»", msgid="<r2@nile.example>")),
        (4, mail("c@away.example", "Automatic reply: out of office", "I'm away until Sunday.", msgid="<r3@away.example>",
                 extra="Auto-Submitted: auto-replied")),
        (5, mail("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Delivery Status Notification (Failure)", bounce,
                 msgid="<b1@google.com>", ctype='multipart/report; report-type=delivery-status; boundary="b1"')),
        (6, mail("office@primebitweb.test", "Re: our own", "a copy of ours", msgid="<o1@primebitweb.test>", in_reply_to="<m1@primebitweb.test>")),
    ]
    r = inbox.check(env["eng"], s)
    assert r["looked_at"] == 6 and r["kept"] == 4 and r["by_kind"] == {"reply": 1, "unsubscribe": 1, "auto_reply": 1, "bounce": 1}
    # read-only, and the newsletter's body was never downloaded
    cmds = " | ".join(Box.commands)
    assert "EXAMINE" in cmds and not any(c.split()[0] in ("STORE", "COPY", "MOVE", "EXPUNGE", "SELECT") for c in Box.commands)
    assert not any(c.startswith("UID FETCH 1 (BODY.PEEK[]") for c in Box.commands) and "UID FETCH 2 (BODY.PEEK[]<0.1000000>)" in cmds
    db.expire_all()
    # the reply: quoted text removed, lead responded, follow-up for today, its waiting follow-up cancelled, CEO told
    rep = db.scalar(select(InboundEmail).where(InboundEmail.kind == "reply"))
    assert rep.outbound_message_id == m1.id and rep.body_text.startswith("تمام، مهتمين") and "«إلغاء»" not in rep.body_text and "كتب" not in rep.body_text
    amal = db.get(Lead, L["amal"].id)
    assert amal.stage == "responded" and amal.next_follow_up_note == "ردّ على الإيميل: رد عليه"
    assert db.get(OutboundMessage, follow.id).status == "cancelled" and db.get(OutboundMessage, follow.id).error_code == "replied"
    assert db.scalar(select(LeadActivity).where(LeadActivity.lead_id == amal.id, LeadActivity.kind == "email")).body.startswith("MSG-")
    assert db.scalar(select(Notification).where(Notification.type == "lead.replied")).link == f"/leads/{amal.id}"
    # «إلغاء»: do-not-contact, everything waiting for that address cancelled, stage kept
    assert db.scalar(select(DoNotContact).where(DoNotContact.value == "b@nile.example")) is not None
    assert db.get(OutboundMessage, nile_wait.id).status == "cancelled" and db.get(Lead, L["nile"].id).stage == "contacted"
    assert db.scalar(select(Notification).where(Notification.type == "lead.unsubscribed")) is not None
    # auto-reply: kept, nothing changes
    assert db.get(Lead, L["away"].id).stage == "qualified"
    assert db.scalar(select(Notification).where(Notification.type == "lead.replied", Notification.title.like("away%"))) is None
    # bounce: the message is marked and the CEO told
    assert db.get(OutboundMessage, m4.id).error_code == "bounced" and db.get(OutboundMessage, m4.id).status == "sent"
    assert db.scalar(select(Notification).where(Notification.type == "message.bounced")).link == f"/messages/{m4.id}"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "inbox.reply")) is not None
    # next check: only what is new; the same email is never kept twice
    Box.commands.clear()
    Box.mails.append((7, mail("owner@amal.example", "Re: again", "وكمان سؤال: المدة كام يوم؟", msgid="<r4@amal.example>")))
    assert inbox.check(env["eng"], s) == {"looked_at": 1, "kept": 1, "by_kind": {"reply": 1}}
    assert inbox.check(env["eng"], s)["looked_at"] == 0
    Box.validity = 778                                 # the server renumbered the folder: read again, keep nothing twice
    assert inbox.check(env["eng"], s)["kept"] == 0
    assert db.scalar(select(InboundEmail.id).where(InboundEmail.kind == "reply", InboundEmail.body_text.like("وكمان%"))) is not None


def test_api_status_and_failures(env, url, imap_port):
    db, s = env["db"], env["s"]
    L = leads(db)
    m1 = sent(db, L["amal"], "<m1@primebitweb.test>")
    db.commit()
    Box.mails = [(1, mail("owner@amal.example", "Re: hi", "مهتمين", msgid="<r1@amal.example>", in_reply_to="<m1@primebitweb.test>"))]
    c = client(s)
    assert client(s, VIEWER).post("/api/v1/inbox/check", headers=ORIGIN).status_code == 403
    r = c.post("/api/v1/inbox/check", headers=ORIGIN).json()
    assert r["result"]["kept"] == 1 and r["enabled"] and r["error"] is None and r["last_7_days"]["reply"] == 1 and r["user"] == "office@primebitweb.test"
    lst = c.get("/api/v1/inbox").json()
    assert lst[0]["kind"] == "reply" and lst[0]["target"]["link"] == f"/leads/{L['amal'].id}" and lst[0]["message"]["code"] == m1.code
    assert c.get(f"/api/v1/messages/{m1.id}").json()["replies"][0]["text"] == "مهتمين"
    assert c.get("/api/v1/inbox", params={"kind": "bounce"}).json() == []
    # off / not set up / wrong password
    assert client(settings(url, imap_port, **{"inbox_read": False})).post("/api/v1/inbox/check", headers=ORIGIN).json()["detail"]["code"] == "inbox_off"
    Box.password = "changed-password-9"
    try:
        r = c.post("/api/v1/inbox/check", headers=ORIGIN)
        assert r.status_code == 502 and r.json()["detail"]["code"] == "auth_failed"
        st = c.get("/api/v1/inbox/status").json()
        assert st["error"].startswith("auth_failed") and st["checked_at"]
        inbox.maybe_check(env["eng"], s)          # the worker never raises
    finally:
        Box.password = "app-password-1234"
    with Session(env["eng"]) as d2:
        get_controls(d2).inbox_checked_at = datetime.now(timezone.utc)
        d2.commit()
        assert inbox.due(d2, s) is False                                          # every INBOX_POLL_MINUTES
        assert inbox.due(d2, settings(url, imap_port, inbox_read=False)) is False
        assert inbox.due(d2, Settings(app_env="test", database_url=url, inbox_read=True)) is False   # no account


def test_settings_defaults():
    s = Settings(app_env="test", smtp_host="smtp.gmail.com", smtp_username="me@gmail.com", smtp_password="x" * 16)
    assert s.imap_server == "imap.gmail.com" and s.imap_user == "me@gmail.com" and s.inbox_configured and not s.inbox_read
    assert not Settings(app_env="test", smtp_host="mail.example.com", smtp_username="a@b.c", smtp_password="x").inbox_configured


def test_text_helpers():
    from email import message_from_bytes, policy

    m = message_from_bytes(mail("a@b.c", "x", "<p>Hello<br>there</p><blockquote>On Sun, Jan 2, 2027 Laila wrote:</blockquote>", msgid="<h@b.c>",
                                ctype="text/html; charset=utf-8"), policy=policy.default)
    assert inbox.new_text(m).startswith("Hello\nthere")
    m = message_from_bytes(mail("a@b.c", "x", "Yes please\n\nOn Sun, Jan 2, 2027 at 10:00 AM Laila <o@p.t>\nwrote:\n> old", msgid="<g@b.c>"),
                           policy=policy.default)
    assert inbox.new_text(m) == "Yes please"
    assert inbox.is_opt_out("إلغاء") and inbox.is_opt_out("please unsubscribe") and inbox.is_opt_out("STOP")
    assert not inbox.is_opt_out("لا شكرا مش محتاجين حاليا بس ممكن نتكلم الشهر الجاي عن الموقع والأسعار والمدة وإلغاء الاشتراك القديم")
    assert not inbox.is_opt_out("مهتمين، ابعتولنا الأسعار")
