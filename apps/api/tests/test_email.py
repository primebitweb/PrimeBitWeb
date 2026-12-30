"""Phase 11.2: email — SMTP sending with clear errors, the outbox and retries, notifications by email, test email."""

import base64
import socketserver
import threading
from datetime import datetime, timedelta, timezone
from email import message_from_bytes

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from app.cli import create_user
from app.core.config import Settings, get_settings
from app.core.email import EmailError, deliver_due, send
from app.core.notify import notify
from app.main import create_app
from app.models import AuditLog, EmailMessage, Notification, SystemControl, User
from app.workflows.worker import tick
from tests.conftest import needs_db, temp_database

pytestmark = needs_db

CEO = ("ceo@primebitweb.com", "Correct-Horse-Battery-9")
VIEWER = ("viewer@primebitweb.com", "Another-Long-Pass-42")
ORIGIN = {"Origin": "http://localhost:3000"}
SMTP_USER, SMTP_PASS = "office@primebitweb.test", "abcdefghijklmnop"


class FakeSMTP(socketserver.StreamRequestHandler):
    """Just enough SMTP: EHLO, AUTH PLAIN, MAIL, RCPT, DATA, QUIT. Keeps what it receives."""
    received: list = []
    rcpts: list = []      # the envelope recipients of each email (To + Cc + Bcc)
    refuse_rcpt = False

    def w(self, line: str) -> None:
        self.wfile.write((line + "\r\n").encode())

    def handle(self) -> None:
        self.w("220 fake ESMTP")
        rcpt: list[str] = []
        while True:
            line = self.rfile.readline().decode().strip()
            if not line:
                return
            cmd = line.split(" ")[0].upper()
            if cmd in ("EHLO", "HELO"):
                self.w("250-fake")
                self.w("250 AUTH PLAIN")
            elif cmd == "AUTH":
                parts = line.split(" ")
                raw = base64.b64decode(parts[2]).decode() if len(parts) > 2 else ""
                _, user, pw = raw.split("\0") if raw.count("\0") == 2 else ("", "", "")
                self.w("235 ok" if (user, pw) == (SMTP_USER, SMTP_PASS) else "535 5.7.8 Username and Password not accepted")
            elif cmd == "MAIL":
                self.w("250 ok")
            elif cmd == "RCPT":
                if FakeSMTP.refuse_rcpt:
                    self.w("550 5.1.1 no such user")
                else:
                    rcpt.append(line)
                    self.w("250 ok")
            elif cmd == "DATA":
                self.w("354 go")
                data = b""
                while True:
                    chunk = self.rfile.readline()
                    if chunk in (b".\r\n", b".\n", b""):
                        break
                    data += chunk
                FakeSMTP.received.append(message_from_bytes(data))
                FakeSMTP.rcpts.append([r.split(":", 1)[1].strip(" <>").lower() for r in rcpt])
                rcpt = []
                self.w("250 queued")
            elif cmd == "QUIT":
                self.w("221 bye")
                return
            else:
                self.w("250 ok")


@pytest.fixture(scope="module")
def smtp_port():
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), FakeSMTP)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


@pytest.fixture(scope="module")
def url():
    with temp_database("test_email") as u:
        eng = create_engine(u)
        with Session(eng) as db:
            create_user(db, CEO[0], "Test CEO", CEO[1], ["ceo"])
            create_user(db, VIEWER[0], "Test Viewer", VIEWER[1], ["viewer"])
            db.commit()
        eng.dispose()
        yield u


def cfg(url, port, **kw):
    v = dict(app_env="test", database_url=url, smtp_host="127.0.0.1", smtp_port=port, smtp_security="none", smtp_username=SMTP_USER,
             smtp_password=SMTP_PASS, smtp_timeout_seconds=3, workflow_worker=False, app_url="http://localhost:3000")
    v.update(kw)
    return Settings(**v)


@pytest.fixture
def env(url, smtp_port, monkeypatch):
    """notify() reads the global settings: point them at the fake server."""
    for k, v in {"SMTP_HOST": "127.0.0.1", "SMTP_PORT": str(smtp_port), "SMTP_SECURITY": "none", "SMTP_USERNAME": SMTP_USER,
                 "SMTP_PASSWORD": SMTP_PASS, "APP_URL": "http://localhost:3000"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    FakeSMTP.received.clear()
    FakeSMTP.refuse_rcpt = False
    eng = create_engine(url)
    with Session(eng) as db:
        db.execute(delete(EmailMessage))
        db.execute(delete(Notification))
        db.execute(update(User).values(email_categories=[], notification_email=None))
        db.execute(update(SystemControl).values(emergency_stop=False, emergency_reason=None))
        db.commit()
    yield eng
    eng.dispose()
    get_settings.cache_clear()


def client(url, port, who=CEO, **kw):
    c = TestClient(create_app(cfg(url, port, **kw)))
    assert c.post("/api/v1/auth/login", json={"email": who[0], "password": who[1]}, headers=ORIGIN).status_code == 200
    return c


def test_send_and_clear_errors(url, smtp_port, env):
    s = cfg(url, smtp_port)
    send(s, "ahmed@example.com", "Hello", "Plain body", "<p>HTML body</p>")
    m = FakeSMTP.received[-1]
    assert m["Subject"] == "Hello" and m["To"] == "ahmed@example.com" and SMTP_USER in m["From"] and "PrimeBitWeb" in m["From"]
    assert {p.get_content_type() for p in m.walk()} >= {"text/plain", "text/html"}
    assert m["Date"] and m["Message-ID"].endswith("@primebitweb.test>") and m["Auto-Submitted"] == "auto-generated"   # what providers expect

    def code(**kw):
        with pytest.raises(EmailError) as e:
            send(cfg(url, smtp_port, **kw), "ahmed@example.com", "x", "y")
        return e.value.code

    assert code(smtp_password="wrong") == "auth_failed"
    assert code(smtp_host="") == "smtp_not_configured"
    assert code(smtp_port=1) == "connect_failed"
    assert code(smtp_security="starttls") == "tls_failed"        # the fake server has no STARTTLS
    FakeSMTP.refuse_rcpt = True
    assert code() == "recipient_refused"


def test_notifications_by_email_queue_and_retries(url, smtp_port, env):
    with Session(env) as db:
        ceo = db.scalar(select(User).where(User.email == CEO[0]))
        viewer = db.scalar(select(User).where(User.email == VIEWER[0]))
        ceo.email_categories, ceo.notification_email = ["workflows", "tasks"], "ahmed@gmail.example"
        db.commit()
        notify(db, [ceo, viewer], "workflow.notice", title="Money to follow up",
               params={"workflow": "Daily money watch", "message_en": "1 overdue", "message_ar": "فاتورة متأخرة"}, link="/workflows/runs/x")
        notify(db, [ceo], "approval.requested", title="Approve AGT-1", params={"code": "APR-0001"}, link="/approvals/x")  # not chosen
        db.commit()
        rows = db.scalars(select(EmailMessage)).all()
        assert len(rows) == 1                                  # only the CEO, only the chosen category
        m = rows[0]
        assert (m.to_address, m.status, m.kind) == ("ahmed@gmail.example", "queued", "notification")
        assert "Daily money watch" in m.subject and "فاتورة متأخرة" in m.body_text
        assert "localhost" not in m.body_text + m.body_html and "افتحه من المنظومة على جهازك" in m.body_text  # no private links
        assert 'dir="rtl"' in m.body_html                       # the CEO reads Arabic
        # delivered by the worker pass
        assert deliver_due(db, get_settings())["sent"] == 1
        db.refresh(m)
        assert m.status == "sent" and m.sent_at and m.attempts == 1
        assert FakeSMTP.received[-1]["To"] == "ahmed@gmail.example"
        # a failing server: retried after 1, 5, 30 minutes, then failed
        bad = cfg(url, smtp_port, smtp_password="wrong")
        notify(db, [ceo], "task.assigned", title="New task", params={"code": "TSK-0009", "title": "Fix the header"}, link="/tasks/x")
        db.commit()
        m2 = db.scalar(select(EmailMessage).where(EmailMessage.status == "queued"))
        assert "مهمة جديدة ليك" in m2.subject and "TSK-0009 Fix the header" in m2.body_text
        now = datetime.now(timezone.utc)
        for i, wait in enumerate((1, 5, 30)):
            assert deliver_due(db, bad, now)["retry"] == 1
            db.refresh(m2)
            assert m2.error_code == "auth_failed" and m2.next_attempt_at == now + timedelta(minutes=wait)
            assert deliver_due(db, bad, now)["retry"] == 0     # not due yet
            now = m2.next_attempt_at
        assert deliver_due(db, bad, now)["failed"] == 1
        db.refresh(m2)
        assert m2.status == "failed" and m2.attempts == 4


def test_emergency_stop_holds_emails(url, smtp_port, env):
    with Session(env) as db:
        ceo = db.scalar(select(User).where(User.email == CEO[0]))
        ceo.email_categories = ["system"]
        db.commit()
        notify(db, [ceo], "system.ai_paused", title="AI paused", params={})
        db.execute(update(SystemControl).values(emergency_stop=True, emergency_reason="test"))
        db.commit()
    tick(env, cfg(url, smtp_port))
    with Session(env) as db:
        assert db.scalar(select(EmailMessage.status)) == "queued" and not FakeSMTP.received
        db.execute(update(SystemControl).values(emergency_stop=False, emergency_reason=None))
        db.commit()
    tick(env, cfg(url, smtp_port))
    with Session(env) as db:
        assert db.scalar(select(EmailMessage.status)) == "sent"


def test_status_test_email_and_profile(url, smtp_port, env):
    c = client(url, smtp_port)
    st = c.get("/api/v1/email/status").json()
    assert st["configured"] and st["from_email"] == SMTP_USER and st["password_set"] is True
    assert SMTP_PASS not in str(st) and "password" not in {k for k in st if k != "password_set"}
    r = c.post("/api/v1/email/test", json={"to": "Ahmed@Example.com"}, headers=ORIGIN).json()
    assert r == {"ok": True, "to": "ahmed@example.com", "code": None, "message": None}
    assert FakeSMTP.received[-1]["Subject"].startswith("PrimeBitWeb: ") and "✓" not in FakeSMTP.received[-1]["Subject"]
    bad = client(url, smtp_port, smtp_password="nope").post("/api/v1/email/test", json={}, headers=ORIGIN).json()
    assert bad["ok"] is False and bad["code"] == "auth_failed" and bad["to"] == CEO[0]
    st = c.get("/api/v1/email/status").json()
    assert st["counts"]["sent"] == 1 and st["counts"]["failed"] == 1 and st["recent"][0]["error_code"] == "auth_failed"
    with Session(env) as db:
        assert {a.action for a in db.scalars(select(AuditLog).where(AuditLog.action.like("email.%")))} == {"email.test_sent", "email.test_failed"}
    v = client(url, smtp_port, VIEWER)
    assert v.get("/api/v1/email/status").status_code == 403 and v.post("/api/v1/email/test", json={}, headers=ORIGIN).status_code == 403
    # profile: which notifications are also emailed, and where
    r = c.patch("/api/v1/auth/me", json={"email_categories": ["workflows", "approvals", "workflows"], "notification_email": "Ahmed@Gmail.example"},
                headers=ORIGIN).json()
    assert r["email_categories"] == ["approvals", "workflows"] and r["notification_email"] == "ahmed@gmail.example"
    assert c.get("/api/v1/auth/me").json()["email_categories"] == ["approvals", "workflows"]
    assert c.patch("/api/v1/auth/me", json={"email_categories": ["money"]}, headers=ORIGIN).status_code == 422
    assert c.patch("/api/v1/auth/me", json={"notification_email": "not-an-email"}, headers=ORIGIN).status_code == 422
    assert c.patch("/api/v1/auth/me", json={"notification_email": ""}, headers=ORIGIN).json()["notification_email"] is None


def test_cli_email_test(url, smtp_port, env, monkeypatch, capsys):
    from app.cli import CliError, email_test

    with Session(env) as db:
        assert email_test(db, "Me@Example.com") == 0
        assert "Sent to me@example.com" in capsys.readouterr().out
        monkeypatch.setenv("SMTP_PASSWORD", "wrong")
        get_settings.cache_clear()
        with pytest.raises(CliError, match=r"auth_failed.*App password"):
            email_test(db, "me@example.com")
        out = capsys.readouterr().out
        assert "password set" in out and "wrong" not in out          # the password itself is never printed


def test_public_links_only():
    from app.core.email import notification_email, public_url

    for private in ("http://localhost:3000", "http://127.0.0.1:3000", "http://192.168.1.20:3000", "http://10.0.0.5", "http://mypc:3000"):
        assert public_url(private) is None
    assert public_url("https://os.primebitweb.com") == "https://os.primebitweb.com"
    _, text, body = notification_email("en", "task.assigned", "tasks", "New task", {}, "/tasks/1", "https://os.primebitweb.com")
    assert "https://os.primebitweb.com/tasks/1" in text and 'href="https://os.primebitweb.com/tasks/1"' in body

