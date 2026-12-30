"""Email (Phase 11.2): see how the company's mail account is set up, and send a test email.

Permission: settings.manage. The SMTP password is never returned: only whether it is set.
"""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import AuthContext, get_db, require_permission
from app.core.email import EmailError, now_utc, send, test_email
from app.models import EmailMessage

router = APIRouter(prefix="/email", tags=["email"])

MANAGE = require_permission("settings.manage")


class TestIn(BaseModel):
    to: EmailStr | None = None


def record_test(db: Session, settings, to: str, user_id, lang: str) -> dict:
    """Send a test email now (not through the queue, so the answer is immediate) and keep it in the outbox."""
    subject, text, html_body = test_email(lang, settings.app_url)
    row = EmailMessage(to_address=to, subject=subject, body_text=text, body_html=html_body, kind="test", status="queued",
                       attempts=1, user_id=user_id)
    db.add(row)
    try:
        send(settings, to, subject, text, html_body)
    except EmailError as e:
        row.status, row.error_code, row.error_message = "failed", e.code, e.message[:500]
        return {"ok": False, "to": to, "code": e.code, "message": e.message}
    row.status, row.sent_at = "sent", now_utc()
    return {"ok": True, "to": to, "code": None, "message": None}


@router.get("/status", summary="How email is set up (no password), and the latest emails")
def email_status(request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    s = request.app.state.settings
    counts = dict(db.execute(select(EmailMessage.status, func.count()).group_by(EmailMessage.status)).all())
    recent = db.scalars(select(EmailMessage).order_by(EmailMessage.created_at.desc()).limit(10)).all()
    return {
        "configured": s.email_configured, "host": s.smtp_host or None, "port": s.smtp_port, "security": s.smtp_security,
        "from_email": s.smtp_sender or None, "from_name": s.smtp_from_name, "username_set": bool(s.smtp_username),
        "password_set": bool(s.smtp_password), "app_url": s.app_url,
        "counts": {k: counts.get(k, 0) for k in ("queued", "sent", "failed")},
        "recent": [{"id": str(m.id), "to": m.to_address, "subject": m.subject, "kind": m.kind, "status": m.status, "attempts": m.attempts,
                    "error_code": m.error_code, "error_message": m.error_message, "sent_at": m.sent_at, "created_at": m.created_at}
                   for m in recent],
    }


@router.post("/test", summary="Send a test email now")
def send_test(body: TestIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    to = str(body.to or auth.user.notification_email or auth.user.email).lower()
    result = record_test(db, request.app.state.settings, to, auth.user.id, auth.user.preferred_language)
    audit.record(db, "email.test_sent" if result["ok"] else "email.test_failed", request=request, user=auth.user,
                 details={"to": to, "code": result["code"]})
    db.commit()
    return result
