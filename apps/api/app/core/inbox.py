"""Reading the company inbox (Phase 15.2): replies to the AI employees' emails, "إلغاء" answers, and bounces.

- Read-only over IMAP: the folder is opened with EXAMINE and messages are fetched with BODY.PEEK, so nothing in the
  mailbox is marked read, moved or deleted.
- For every new email only a few headers are read first. Its body is downloaded only when the email is about us:
  it answers one of our messages (In-Reply-To / References = the Message-ID we sent), comes from a known lead or
  client, or is a bounce. Anything else is skipped and nothing of it is kept.
- A reply moves the lead to "responded", cancels follow-ups still waiting for it, sets a follow-up for today and
  notifies the CEO. "إلغاء" / unsubscribe adds the address to do-not-contact. An auto-reply (out of office) is kept
  but changes nothing. A bounce marks the message and tells the CEO the address doesn't work.
"""

from __future__ import annotations

import email
import html
import imaplib
import logging
import re
import socket
import ssl
import threading
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core import audit
from app.core.approvals import get_controls
from app.core.config import Settings
from app.core.notify import notify, users_with_permission
from app.models import (ApprovalRequest, Client, DoNotContact, InboundEmail, Invoice, Lead, LeadActivity, OutboundMessage,
                        Project)

logger = logging.getLogger("app.inbox")

MAX_PER_PASS = 200             # emails looked at per check (the rest wait for the next one)
MAX_BYTES = 1_000_000          # at most this much of one email is downloaded
MAX_TEXT = 8000
MATCH_BY_ADDRESS_DAYS = 120    # a reply without references still belongs to our latest email to that address
OPEN = ("queued", "drafting", "pending_approval", "ready")
REPLIED_FROM = ("new", "researching", "qualified", "contact_prepared", "contacted")
OPT_OUT = ("إلغاء", "الغاء", "إلغاء الاشتراك", "الغي", "ألغي", "unsubscribe", "stop", "remove me")
AUTO_SUBJECTS = ("automatic reply", "auto:", "autoreply", "auto-reply", "out of office", "رد تلقائي", "الرد التلقائي")
HEADERS = "(BODY.PEEK[HEADER.FIELDS (FROM IN-REPLY-TO REFERENCES CONTENT-TYPE MESSAGE-ID)])"


class InboxError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


# ---------- IMAP ----------

def connect(settings: Settings) -> imaplib.IMAP4:
    host, port = settings.imap_server, settings.imap_port
    if not settings.inbox_configured:
        raise InboxError("inbox_not_configured", "Reading the inbox isn't set up: it needs SMTP_USERNAME / SMTP_PASSWORD (or IMAP_*) in .env")
    try:
        if settings.imap_security == "ssl":
            m: imaplib.IMAP4 = imaplib.IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(), timeout=20)
        else:
            m = imaplib.IMAP4(host, port, timeout=20)
    except (socket.timeout, TimeoutError):
        raise InboxError("timeout", f"The mail server {host}:{port} didn't answer") from None
    except ssl.SSLError:
        raise InboxError("tls_failed", f"Secure connection to {host}:{port} failed") from None
    except OSError as e:
        raise InboxError("connect_failed", f"Couldn't reach {host}:{port} ({e.__class__.__name__})") from None
    try:
        m.login(settings.imap_user, settings.imap_password or settings.smtp_password)
    except imaplib.IMAP4.error:
        _logout(m)
        raise InboxError("auth_failed", "The mail server refused the sign-in (Gmail: turn on IMAP in Gmail's settings and use the app password)") from None
    return m


def _logout(m: imaplib.IMAP4) -> None:
    try:
        m.logout()
    except Exception:  # noqa: BLE001
        pass


def _open(m: imaplib.IMAP4, settings: Settings) -> int:
    """Open the folder read-only; returns its UIDVALIDITY."""
    try:
        typ, _ = m.select(f'"{settings.imap_folder}"', readonly=True)
    except imaplib.IMAP4.error:
        typ = "NO"
    if typ != "OK":
        raise InboxError("folder_not_found", f"The folder {settings.imap_folder} doesn't exist")
    _, v = m.response("UIDVALIDITY")
    try:
        return int(v[0])
    except (TypeError, ValueError, IndexError):
        raise InboxError("imap_failed", "The mail server didn't give the folder's UIDVALIDITY") from None


def _uids(m: imaplib.IMAP4, settings: Settings, validity: int, state_validity: int | None, last_uid: int | None) -> list[int]:
    if state_validity == validity and last_uid is not None:
        typ, data = m.uid("SEARCH", None, "UID", f"{last_uid + 1}:*")
        floor = last_uid
    else:   # first check, or the server renumbered the folder: only recent mail
        since = (datetime.now(timezone.utc) - timedelta(days=settings.inbox_first_days)).strftime("%d-%b-%Y")
        typ, data = m.uid("SEARCH", None, "SINCE", since)
        floor = 0
    if typ != "OK":
        raise InboxError("imap_failed", "The mail server refused the search")
    return sorted(u for u in (int(x) for x in (data[0] or b"").split()) if u > floor)


def _fetch(m: imaplib.IMAP4, uid: int, what: str) -> bytes:
    typ, data = m.uid("FETCH", str(uid), what)
    if typ != "OK":
        raise InboxError("imap_failed", "The mail server refused to give an email")
    return b"".join(p[1] for p in data if isinstance(p, tuple))


def test_connection(settings: Settings) -> dict[str, Any]:
    """For inbox-test: sign in, open the folder read-only, count recent emails. Changes nothing."""
    m = connect(settings)
    try:
        validity = _open(m, settings)
        recent = _uids(m, settings, validity, None, None)
        return {"server": settings.imap_server, "user": settings.imap_user, "folder": settings.imap_folder, "recent": len(recent),
                "days": settings.inbox_first_days}
    finally:
        _logout(m)


# ---------- reading one email ----------

IDS = re.compile(r"<[^<>\s]{3,250}>")
QUOTE_HEAD = re.compile(r"(wrote|كتب|كتبت)\s*:\s*$", re.I)
QUOTE_LINE = re.compile(r"^\s*(-{2,}\s*(original message|الرسالة الأصلية)|_{5,}|from:\s|من:\s|sent from my )", re.I)


def _ids(*values: str | None) -> list[str]:
    return [x for v in values if v for x in IDS.findall(str(v))]


def new_text(msg: EmailMessage) -> str:
    """The text the person wrote (quoted earlier emails removed)."""
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        text = part.get_content()
    except (LookupError, ValueError):
        text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    if part.get_content_type() == "text/html":
        text = re.sub(r"(?is)<(script|style).*?</\1>", "", text)
        text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", text)
        text = html.unescape(re.sub(r"<[^>]+>", "", text))
    out: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        s = line.strip()
        if s.startswith(">") or QUOTE_LINE.match(s):
            break
        if QUOTE_HEAD.search(s) and (s.startswith(("On ", "في ")) or (out and out[-1].strip().startswith(("On ", "في ")))):
            if out and out[-1].strip().startswith(("On ", "في ")) and not s.startswith(("On ", "في ")):
                out.pop()
            break
        out.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()[:MAX_TEXT]


def is_auto(msg: EmailMessage, subject: str) -> bool:
    auto = (msg.get("Auto-Submitted") or "").strip().lower()
    if auto and auto != "no":
        return True
    if msg.get("X-Autoreply") or msg.get("X-Autorespond") or (msg.get("Precedence") or "").strip().lower() in ("auto_reply", "bulk", "junk", "list"):
        return True
    return subject.strip().lower().startswith(AUTO_SUBJECTS)


def is_opt_out(text: str) -> bool:
    """A short answer that asks to stop (the line at the end of our first messages says: reply «إلغاء»)."""
    t = re.sub(r"[«»\"'.!،,؟?:\-]+", " ", text).strip().lower()
    if not t or len(t) > 80:   # a short answer only: a longer email that mentions "إلغاء" is a real reply
        return False
    words = set(t.split())
    return any((w in t) if " " in w else (w in words) for w in OPT_OUT)


def _own(settings: Settings) -> set[str]:
    return {a.strip().lower() for a in (settings.smtp_sender, settings.company_email, settings.imap_user) if a and "@" in a}


def _message_for(db: Session, refs: list[str], from_email: str) -> OutboundMessage | None:
    if refs:
        m = db.scalar(select(OutboundMessage).where(OutboundMessage.email_ref.in_(refs)).order_by(OutboundMessage.sent_at.desc()).limit(1))
        if m is not None:
            return m
    since = datetime.now(timezone.utc) - timedelta(days=MATCH_BY_ADDRESS_DAYS)
    return db.scalar(select(OutboundMessage).where(OutboundMessage.channel == "email", OutboundMessage.status == "sent",
                                                   func.lower(OutboundMessage.to_email) == from_email, OutboundMessage.sent_at >= since)
                     .order_by(OutboundMessage.sent_at.desc()).limit(1))


def _records(db: Session, m: OutboundMessage | None, from_email: str) -> tuple[Lead | None, Client | None]:
    lead = db.get(Lead, m.lead_id) if m is not None and m.lead_id else None
    client = db.get(Client, m.client_id) if m is not None and m.client_id else None
    if m is not None and m.invoice_id and client is None:
        inv = db.get(Invoice, m.invoice_id)
        client = db.get(Client, inv.client_id) if inv is not None and inv.client_id else None
    if m is not None and m.project_id and client is None:
        p = db.get(Project, m.project_id)
        client = db.get(Client, p.client_id) if p is not None and p.client_id else None
    if lead is None and client is None:
        lead = db.scalar(select(Lead).where(func.lower(Lead.email) == from_email).order_by(Lead.created_at.desc()).limit(1))
        if lead is None:
            client = db.scalar(select(Client).where(func.lower(Client.email) == from_email).order_by(Client.created_at.desc()).limit(1))
    return lead, client


def about_us(db: Session, settings: Settings, headers: bytes) -> bool:
    """From the headers only: is this email worth downloading?"""
    h = email.message_from_bytes(headers, policy=policy.default)
    from_email = parseaddr(str(h.get("From") or ""))[1].strip().lower()
    if not from_email or from_email in _own(settings):
        return False
    if from_email.split("@")[0] in ("mailer-daemon", "postmaster") or h.get_content_type() == "multipart/report":
        return True
    refs = _ids(h.get("In-Reply-To"), h.get("References"))
    if refs and db.scalar(select(OutboundMessage.id).where(OutboundMessage.email_ref.in_(refs)).limit(1)):
        return True
    return bool(db.scalar(select(OutboundMessage.id).where(func.lower(OutboundMessage.to_email) == from_email).limit(1))
                or db.scalar(select(Lead.id).where(func.lower(Lead.email) == from_email).limit(1))
                or db.scalar(select(Client.id).where(func.lower(Client.email) == from_email).limit(1)))


def _cancel_open(db: Session, *, lead: Lead | None, email_addr: str | None, kinds: tuple[str, ...] | None, code: str, note: str) -> int:
    q = select(OutboundMessage).where(OutboundMessage.status.in_(OPEN))
    conds = []
    if lead is not None:
        conds.append(OutboundMessage.lead_id == lead.id)
    if email_addr:
        conds.append(func.lower(OutboundMessage.to_email) == email_addr)
    if not conds:
        return 0
    from sqlalchemy import or_

    q = q.where(or_(*conds))
    if kinds:
        q = q.where(OutboundMessage.kind.in_(kinds))
    n = 0
    for o in db.scalars(q):
        o.status, o.error_code, o.error_message = "cancelled", code, note[:500]
        r = db.get(ApprovalRequest, o.approval_id) if o.approval_id else None
        if r is not None and r.status in ("pending", "approved"):
            r.status, r.decided_at, r.decision_note = "cancelled", datetime.now(timezone.utc), note[:500]
        n += 1
    return n


def _recipients(db: Session):
    return users_with_permission(db, "approvals.decide")


def process(db: Session, settings: Settings, validity: int, uid: int, raw: bytes) -> InboundEmail | None:
    """Keep and act on one downloaded email, or return None when it isn't about us."""
    msg: EmailMessage = email.message_from_bytes(raw, policy=policy.default)   # type: ignore[assignment]
    from_name, from_email = parseaddr(str(msg.get("From") or ""))
    from_email = from_email.strip().lower()
    if not from_email or from_email in _own(settings):
        return None
    message_id = (_ids(msg.get("Message-ID")) or [None])[0]
    if message_id and db.scalar(select(InboundEmail.id).where(InboundEmail.message_id == message_id).limit(1)):
        return None
    try:
        received = parsedate_to_datetime(str(msg.get("Date"))) if msg.get("Date") else None
    except (TypeError, ValueError):
        received = None
    received = received if received and received.tzinfo else datetime.now(timezone.utc)
    subject = str(msg.get("Subject") or "")[:300]
    now = datetime.now(timezone.utc)
    base = {"imap_uidvalidity": validity, "imap_uid": uid, "message_id": message_id, "from_email": from_email[:254],
            "from_name": (from_name or "")[:200] or None, "subject": subject or None, "received_at": received}

    # a bounce: the mail server says our email didn't arrive
    if from_email.split("@")[0] in ("mailer-daemon", "postmaster") or msg.get_content_type() == "multipart/report":
        refs = [x.decode() for x in re.findall(rb"(?im)^message-id:\s*(<[^<>\s]+>)", raw)]
        m = db.scalar(select(OutboundMessage).where(OutboundMessage.email_ref.in_(refs)).limit(1)) if refs else None
        if m is None:
            return None
        lead, client = _records(db, m, (m.to_email or "").lower())
        row = InboundEmail(kind="bounce", outbound_message_id=m.id, lead_id=lead.id if lead else None, client_id=client.id if client else None,
                           body_text=new_text(msg)[:2000] or None, **base)
        db.add(row)
        m.error_code, m.error_message = "bounced", f"The email to {m.to_email} came back: the address doesn't exist or refused it"
        if lead is not None:
            db.add(LeadActivity(lead_id=lead.id, kind="note", body=f"{m.code}: الإيميل رجع — العنوان {m.to_email} مش شغال", occurred_at=now))
        db.flush()
        notify(db, _recipients(db), "message.bounced", title=f"Email came back: {m.code} to {m.to_email}",
               params={"code": m.code, "email": m.to_email, "name": (lead.name if lead else client.name if client else m.to_name) or m.to_email},
               link=f"/messages/{m.id}", entity=("message", m.id), need="approvals.decide", severity="warning")
        audit.record(db, "inbox.bounce", actor_type="system", actor_label="inbox", entity_type="message", entity_id=m.id,
                     details={"code": m.code, "to": m.to_email})
        return row

    m = _message_for(db, _ids(msg.get("In-Reply-To"), msg.get("References")), from_email)
    lead, client = _records(db, m, from_email)
    if lead is None and client is None and m is None:
        return None
    text = new_text(msg)
    kind = "auto_reply" if is_auto(msg, subject) else "unsubscribe" if is_opt_out(text) else "reply"
    row = InboundEmail(kind=kind, outbound_message_id=m.id if m else None, lead_id=lead.id if lead else None,
                       client_id=client.id if client else None, body_text=text or None, **base)
    db.add(row)
    db.flush()
    who = (lead.name if lead else client.name if client else None) or from_name or from_email
    link = f"/leads/{lead.id}" if lead else f"/clients/{client.id}" if client else f"/messages/{m.id}"
    snippet = re.sub(r"\s+", " ", text)[:240]
    ref = f"{m.code}: " if m else ""
    if kind == "auto_reply":
        if lead is not None:
            db.add(LeadActivity(lead_id=lead.id, kind="note", body=f"{ref}رد تلقائي ({subject[:120]})", occurred_at=received))
    elif kind == "unsubscribe":
        if not db.scalar(select(DoNotContact.id).where(DoNotContact.kind == "email", DoNotContact.value == from_email)):
            db.add(DoNotContact(kind="email", value=from_email, reason=f"Replied «{snippet[:60]}» to {m.code if m else 'our email'}"))
        n = _cancel_open(db, lead=lead, email_addr=from_email, kinds=None, code="do_not_contact", note="Asked not to be contacted (replied by email)")
        if lead is not None:
            db.add(LeadActivity(lead_id=lead.id, kind="email", body=f"{ref}طلب منعرفش نكلمه تاني («{snippet[:80]}») — اتضاف لقائمة ممنوع التواصل",
                                occurred_at=received))
        notify(db, _recipients(db), "lead.unsubscribed", title=f"{who} asked not to be contacted again", body=snippet or None,
               params={"name": who, "email": from_email, "cancelled": n}, link=link, need="approvals.decide")
        audit.record(db, "do_not_contact.unsubscribed", actor_type="system", actor_label="inbox", entity_type="inbound_email", entity_id=row.id,
                     details={"email": from_email, "message": m.code if m else None, "cancelled": n})
    else:
        n = 0
        if lead is not None:
            db.add(LeadActivity(lead_id=lead.id, kind="email", body=f"{ref}ردّ: {subject[:120]} — {snippet}", occurred_at=received))
            if lead.stage in REPLIED_FROM:
                lead.stage = "responded"
            lead.next_follow_up_at = now
            lead.next_follow_up_note = "ردّ على الإيميل: رد عليه"
            n = _cancel_open(db, lead=lead, email_addr=None, kinds=("follow_up",), code="replied", note="The lead replied")
        notify(db, _recipients(db), "lead.replied", title=f"{who} replied: {subject[:120]}", body=snippet or None,
               params={"name": who, "subject": subject[:120], "code": m.code if m else None}, link=link, need="approvals.decide")
        audit.record(db, "inbox.reply", actor_type="system", actor_label="inbox", entity_type="inbound_email", entity_id=row.id,
                     details={"from": from_email, "message": m.code if m else None, "lead": str(lead.id) if lead else None,
                              "client": str(client.id) if client else None, "cancelled_follow_ups": n})
    return row


# ---------- one check of the inbox ----------

_lock = threading.Lock()


def check(engine: Engine, settings: Settings) -> dict[str, Any]:
    """Read what is new since the last check. Returns counts; a failure is kept on system_controls for the screens."""
    if not _lock.acquire(blocking=False):
        return {"busy": True}
    result: dict[str, Any] = {"looked_at": 0, "kept": 0, "by_kind": {}}
    try:
        with Session(engine) as db:
            c = get_controls(db)
            state_validity, last_uid = c.inbox_uidvalidity, c.inbox_last_uid
            c.inbox_checked_at = datetime.now(timezone.utc)
            db.commit()
        try:
            m = connect(settings)
        except InboxError as e:
            _fail(engine, e)
            raise
        try:
            validity = _open(m, settings)
            uids = _uids(m, settings, validity, state_validity, last_uid)[:MAX_PER_PASS]
            with Session(engine) as db:
                c = get_controls(db)
                if c.inbox_uidvalidity != validity:
                    c.inbox_uidvalidity, c.inbox_last_uid = validity, None
                for uid in uids:
                    result["looked_at"] += 1
                    if about_us(db, settings, _fetch(m, uid, HEADERS)):
                        raw = _fetch(m, uid, f"(BODY.PEEK[]<0.{MAX_BYTES}>)")
                        row = process(db, settings, validity, uid, raw)
                        if row is not None:
                            result["kept"] += 1
                            result["by_kind"][row.kind] = result["by_kind"].get(row.kind, 0) + 1
                    c.inbox_last_uid = uid
                    db.commit()
                c.inbox_error = None
                db.commit()
        except InboxError as e:
            _fail(engine, e)
            raise
        except (imaplib.IMAP4.error, OSError) as e:
            err = InboxError("imap_failed", f"Reading the inbox stopped: {str(e)[:150]}")
            _fail(engine, err)
            raise err from None
        finally:
            _logout(m)
        return result
    finally:
        _lock.release()


def _fail(engine: Engine, e: InboxError) -> None:
    with Session(engine) as db:
        get_controls(db).inbox_error = f"{e.code}: {e.message}"[:300]
        db.commit()


def due(db: Session, settings: Settings) -> bool:
    if not (settings.inbox_read and settings.inbox_configured):
        return False
    last = get_controls(db).inbox_checked_at
    return last is None or datetime.now(timezone.utc) - last >= timedelta(minutes=settings.inbox_poll_minutes)


def maybe_check(engine: Engine, settings: Settings) -> None:
    """Called by the worker on every tick: checks when the poll interval has passed. Never raises."""
    try:
        with Session(engine) as db:
            if not due(db, settings):
                return
        check(engine, settings)
    except InboxError as e:
        logger.warning("Inbox check failed: %s", e.code)
    except Exception:  # noqa: BLE001
        logger.exception("Inbox check failed")
