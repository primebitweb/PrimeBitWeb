"""Email (Phase 11.2): sending through the company's SMTP account, and emailing notifications.

- `send()` talks to the SMTP server (STARTTLS / SSL, with a timeout) and turns failures into clear codes
  (auth_failed, connect_failed, timeout, tls_failed, sender_refused, recipient_refused, send_failed).
- Emails are queued in `email_messages` and sent by the background worker (`deliver_due()`), with retries after
  1, 5 and 30 minutes; nothing is sent during the emergency stop.
- `queue_notification_emails()` is called by `notify()`: a person who turned on email for a category gets each
  new notification of that category by email too, in their language, with a link to it.

Only the CEO's own notifications go out in this phase; nothing is emailed to clients.
"""

from __future__ import annotations

import html
import smtplib
import socket
import ssl
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage as MimeMessage
from email.utils import formataddr, formatdate, make_msgid
from ipaddress import ip_address
from urllib.parse import urlparse
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import EmailMessage, User
from app.models.email import MAX_EMAIL_ATTEMPTS

RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30))
SEND_PER_TICK = 20


class EmailError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def public_url(url: str) -> str | None:
    """The address only if people outside this PC can open it. Links to localhost or a private network look
    suspicious to spam filters and don't open on the phone, so emails leave them out."""
    host = (urlparse(url).hostname or "").lower()
    if not host or host == "localhost" or host.endswith(".local") or "." not in host:
        return None
    try:
        ip = ip_address(host)
    except ValueError:
        return url
    return None if ip.is_private or ip.is_loopback or ip.is_link_local else url


def send(settings: Settings, to: str, subject: str, text: str, html_body: str | None = None, *, automated: bool = True,
         cc: list[str] | None = None, bcc: list[str] | None = None, reply_to: str | None = None) -> str:
    """Send one email now. Raises EmailError with a code the screens can explain.

    Headers that mail providers expect from a well-behaved sender are always set: Date, Message-ID, From with a
    name, and, for automatic emails, Auto-Submitted (so auto-replies don't answer them). Returns the Message-ID."""
    if not settings.email_configured:
        raise EmailError("smtp_not_configured", "Email isn't set up: add SMTP_HOST, SMTP_USERNAME and SMTP_PASSWORD to .env")
    msg = MimeMessage()
    msg["From"] = formataddr((settings.smtp_from_name, settings.smtp_sender))
    msg["To"] = to
    if cc:
        msg["Cc"] = ", ".join(cc)
    if bcc:
        msg["Bcc"] = ", ".join(bcc)   # smtplib sends to it and leaves the header out
    if reply_to:
        msg["Reply-To"] = reply_to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=settings.smtp_sender.split("@", 1)[1])
    if automated:
        msg["Auto-Submitted"] = "auto-generated"
    msg.set_content(text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    ctx = ssl.create_default_context()
    timeout = settings.smtp_timeout_seconds
    try:
        if settings.smtp_security == "ssl":
            server: smtplib.SMTP = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=timeout, context=ctx)
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=timeout)
        with server:
            server.ehlo()
            if settings.smtp_security == "starttls":
                server.starttls(context=ctx)
                server.ehlo()
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(msg)
        return str(msg["Message-ID"])
    except smtplib.SMTPAuthenticationError:
        raise EmailError("auth_failed", "The mail server refused the username or password (Gmail: use an App password, not your normal password)") from None
    except smtplib.SMTPSenderRefused:
        raise EmailError("sender_refused", f"The mail server refused the sender {settings.smtp_sender}") from None
    except smtplib.SMTPRecipientsRefused:
        raise EmailError("recipient_refused", f"The mail server refused the address {to}") from None
    except smtplib.SMTPNotSupportedError:
        raise EmailError("tls_failed", "The server doesn't support this security: check SMTP_SECURITY and SMTP_PORT") from None
    except ssl.SSLError as e:
        raise EmailError("tls_failed", f"Secure connection failed ({e.__class__.__name__}): check SMTP_SECURITY and SMTP_PORT") from None
    except (socket.timeout, TimeoutError):
        raise EmailError("timeout", f"The mail server {settings.smtp_host}:{settings.smtp_port} didn't answer in {timeout} seconds") from None
    except (socket.gaierror, ConnectionError, OSError) as e:
        if isinstance(e, smtplib.SMTPException):
            raise EmailError("send_failed", f"The mail server refused the email: {str(e)[:200]}") from None
        raise EmailError("connect_failed", f"Couldn't reach {settings.smtp_host}:{settings.smtp_port} ({e.__class__.__name__})") from None
    except smtplib.SMTPException as e:
        raise EmailError("send_failed", f"The mail server refused the email: {str(e)[:200]}") from None


# ---------- the look of an email ----------

def layout(lang: str, heading: str, body: str, link: str | None, link_label: str, footer: str) -> str:
    rtl = lang == "ar"
    e = html.escape
    paragraphs = "".join(f'<p style="margin:0 0 10px">{e(line) or "&nbsp;"}</p>' for line in body.split("\n"))
    button = (f'<p style="margin:20px 0 0"><a href="{e(link)}" style="background:#1d56f8;color:#fff;padding:10px 18px;'
              f'text-decoration:none;font-weight:bold;display:inline-block">{e(link_label)}</a></p>') if link else ""
    return (f'<!doctype html><html lang="{lang}" dir="{"rtl" if rtl else "ltr"}"><body style="margin:0;background:#f1f3f1;'
            f'font-family:Tahoma,Arial,sans-serif;color:#010f2a"><div style="max-width:560px;margin:0 auto;padding:24px">'
            f'<p style="font-weight:bold;font-size:18px;margin:0 0 16px">PrimeBitWeb</p>'
            f'<div style="background:#fff;border:1px solid #dde1dd;padding:20px;text-align:{"right" if rtl else "left"}">'
            f'<p style="font-weight:bold;font-size:16px;margin:0 0 12px">{e(heading)}</p>{paragraphs}{button}</div>'
            f'<p style="font-size:12px;color:#4f5666;margin:12px 0 0">{e(footer)}</p></div></body></html>')


AR_LABEL = {
    "approval.requested": "طلب موافقة جديد", "approval.approved": "اتوافق على طلب", "approval.rejected": "اترفض طلب",
    "approval.cancelled": "اتلغى طلب موافقة", "approval.expiring": "طلب موافقة قرّب ينتهي", "approval.expired": "طلب موافقة انتهى",
    "task.assigned": "مهمة جديدة ليك", "task.completed": "مهمة خلصت", "task.due_today": "مهمة مستحقة النهارده", "task.overdue": "مهمة متأخرة",
    "lead.follow_up_due": "ميعاد متابعة عميل محتمل", "lead.received": "رسالة جديدة من الموقع", "leads.campaign_done": "حملة البحث عن عملاء خلصت", "task.output_ready": "ناتج جاهز للمراجعة", "project.ready_to_close": "مشروع جاهز يتقفل", "system.emergency_stop_on": "الإيقاف الطارئ اشتغل",
    "system.emergency_stop_off": "الإيقاف الطارئ اتشال", "system.ai_paused": "الذكاء الاصطناعي اتوقف مؤقتًا",
    "system.ai_resumed": "الذكاء الاصطناعي رجع يشتغل", "workflow.notice": "تنبيه من سير العمل", "workflow.failed": "سير عمل ما كملش",
    "team.announcement": "إعلان للفريق", "message.ready": "رسالة واتساب جاهزة تبعتها",
    "lead.replied": "عميل ردّ على الإيميل", "lead.unsubscribed": "عميل طلب منبعتلوش تاني", "message.bounced": "إيميل رجع (العنوان مش شغال)", "lead.no_reply": "عميل مردّش بعد المتابعات",
}
CATEGORY_AR = {"approvals": "الموافقات", "tasks": "المهام", "leads": "العملاء المحتملين", "workflows": "سير العمل", "system": "النظام"}


def notification_text(lang: str, type_: str, title: str, params: dict[str, Any]) -> tuple[str, str]:
    """(heading, body) of a notification in the reader's language: used by emails and push notifications."""
    if type_ == "workflow.notice":
        heading = str((params.get("workflow_ar") if lang == "ar" else None) or params.get("workflow") or "PrimeBitWeb")
        body = str(params.get(f"message_{lang}") or params.get("message_en") or title)
    elif type_ == "lead.received":
        heading = AR_LABEL[type_] if lang == "ar" else "New message from the website"
        who = " — ".join(str(params[k]) for k in ("name", "company", "service") if params.get(k))
        body = f"{who}\n\n{params['message']}" if params.get("message") else who or title
    elif lang == "ar":
        heading = AR_LABEL.get(type_, "تنبيه جديد")
        detail = " ".join(str(params[k]) for k in ("code", "title", "name") if params.get(k))
        body = detail or title
    else:
        heading, body = title, ""
    return heading, body


def notification_email(lang: str, type_: str, category: str, title: str, params: dict[str, Any], link: str | None,
                       app_url: str) -> tuple[str, str, str]:
    """(subject, text, html) for one notification, in the reader's language."""
    base = public_url(app_url)
    url = (f"{base.rstrip('/')}{link}" if link else base) if base else None
    heading, body = notification_text(lang, type_, title, params)
    if lang == "ar":
        label, footer = "افتح في المنظومة", f"بيوصلك الإيميل ده عشان شغّلت إيميلات «{CATEGORY_AR.get(category, category)}» من الإعدادات."
    else:
        label, footer = "Open in the system", f"You get this email because you turned on email for “{category}” in Settings."
    subject = f"PrimeBitWeb: {heading}"[:240]
    where = f"{label}: {url}" if url else ("افتحه من المنظومة على جهازك." if lang == "ar" else "Open it in the system on your computer.")
    text = f"{heading}\n\n{body}\n\n{where}\n\n{footer}".replace("\n\n\n\n", "\n\n")
    return subject, text, layout(lang, heading, body, url, label, footer)


def test_email(lang: str, app_url: str) -> tuple[str, str, str]:
    url = public_url(app_url)
    if lang == "ar":
        heading = "إعدادات الإيميل مظبوطة"
        body = ("أهلًا،\nالرسالة دي من نظام تشغيل PrimeBitWeb عشان نتأكد إن الإيميلات بتوصلك.\n"
                "من دلوقتي هتوصلك على العنوان ده التنبيهات اللي اخترتها من الإعدادات.")
        label, footer = "افتح المنظومة", "اتبعتت لما دوست «ابعت إيميل تجربة» أو شغّلت email-test.ps1."
    else:
        heading = "Your email settings work"
        body = ("Hello,\nThis message from the PrimeBitWeb company system confirms that emails reach you.\n"
                "From now on, the notifications you chose in Settings come to this address.")
        label, footer = "Open the system", "Sent when you pressed “Send test email” or ran email-test.ps1."
    text = f"{heading}\n\n{body}\n\n{f'{label}: {url}' if url else ''}\n\n{footer}".replace("\n\n\n\n", "\n\n")
    return f"PrimeBitWeb: {heading}", text, layout(lang, heading, body, url, label, footer)


# ---------- queue and delivery ----------

def queue_notification_emails(db: Session, settings: Settings, notification_ids: list[uuid.UUID], type_: str, category: str,
                              title: str, params: dict[str, Any], link: str | None) -> int:
    """Queue an email for every new notification whose person turned on email for this category."""
    if not notification_ids or not settings.email_configured:
        return 0
    from app.models import Notification

    rows = db.execute(select(Notification.id, User).join(User, User.id == Notification.user_id)
                      .where(Notification.id.in_(notification_ids), User.is_active.is_(True),
                             User.email_categories.contains([category]))).all()
    for nid, user in rows:
        subject, text, body = notification_email(user.preferred_language, type_, category, title, params, link, settings.app_url)
        db.add(EmailMessage(to_address=user.notification_email or user.email, subject=subject, body_text=text, body_html=body,
                            kind="notification", status="queued", attempts=0, user_id=user.id, notification_id=nid))
    return len(rows)


def deliver_due(db: Session, settings: Settings, now: datetime | None = None) -> dict[str, int]:
    """Send queued emails that are due. Called by the worker (not during the emergency stop)."""
    now = now or now_utc()
    stats = {"sent": 0, "failed": 0, "retry": 0}
    if not settings.email_configured:
        return stats
    due = db.scalars(select(EmailMessage).where(EmailMessage.status == "queued",
                                                (EmailMessage.next_attempt_at.is_(None)) | (EmailMessage.next_attempt_at <= now))
                     .order_by(EmailMessage.created_at).limit(SEND_PER_TICK).with_for_update(skip_locked=True)).all()
    for m in due:
        m.attempts += 1
        try:
            send(settings, m.to_address, m.subject, m.body_text, m.body_html)
        except EmailError as e:
            m.error_code, m.error_message = e.code, e.message[:500]
            if m.attempts >= MAX_EMAIL_ATTEMPTS or e.code in ("smtp_not_configured", "recipient_refused"):
                m.status, m.next_attempt_at = "failed", None
                stats["failed"] += 1
            else:
                m.next_attempt_at = now + RETRY_AFTER[min(m.attempts - 1, len(RETRY_AFTER) - 1)]
                stats["retry"] += 1
        else:
            m.status, m.sent_at, m.next_attempt_at, m.error_code, m.error_message = "sent", now_utc(), None, None, None
            stats["sent"] += 1
        db.commit()
    return stats
