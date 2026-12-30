"""Phase 11.3: send a quotation or an invoice to the client by email.

Only after the person confirms in the send dialog (`confirm: true`): that click is the CEO's explicit approval to
contact the client. Sent right away (not queued), so the answer says whether it really went; a failed send changes
nothing. Never during the emergency stop. Replies go to COMPANY_EMAIL when it is set. Every send is audited.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.api.v1.quotations import problem
from app.core import audit
from app.core.approvals import get_controls
from app.core.config import Settings
from app.core.deps import AuthContext, get_db, require_permission
from app.core.documents_email import default_message, default_subject, history, render
from app.core.email import EmailError, now_utc, send
from app.models import EmailMessage, Invoice, Quotation


class SendIn(BaseModel):
    to: EmailStr
    cc: list[EmailStr] = Field(default_factory=list, max_length=5)
    copy_me: bool = True
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=4000)
    confirm: bool = False

    _s = field_validator("subject", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)


def draft(doc: Quotation | Invoice, auth: AuthContext, settings: Settings) -> dict[str, Any]:
    """What the send dialog starts with, and how the document will look in the email."""
    message = default_message(doc, auth.user.full_name, settings)
    _, body = render(doc, message, settings)
    return {"to": doc.customer_email, "subject": default_subject(doc, settings), "message": message, "html": body,
            "copy_to": auth.user.notification_email or auth.user.email, "reply_to": settings.company_email or None,
            "configured": settings.email_configured}


def send_document(db: Session, request: Request, auth: AuthContext, settings: Settings, doc: Quotation | Invoice, kind: str,
                  body: SendIn) -> dict[str, Any]:
    if not body.confirm:
        raise problem(422, "confirm_required", "Confirm in the send dialog before anything is sent to the client", "confirm")
    if get_controls(db).emergency_stop:
        raise problem(409, "emergency_stop", "The emergency stop is on: nothing is sent to clients")
    to = str(body.to).lower()
    cc = sorted({str(x).lower() for x in body.cc} - {to})
    me = (auth.user.notification_email or auth.user.email).lower()
    bcc = [me] if body.copy_me and me != to and me not in cc else []
    text, html_body = render(doc, body.message.strip(), settings)
    row = EmailMessage(to_address=to, cc=", ".join(cc) or None, subject=body.subject, body_text=text, body_html=html_body, kind=kind,
                       status="queued", attempts=1, user_id=auth.user.id, entity_type=kind, entity_id=doc.id)
    db.add(row)
    try:
        send(settings, to, body.subject, text, html_body, automated=False, cc=cc, bcc=bcc, reply_to=settings.company_email or None)
    except EmailError as e:
        row.status, row.error_code, row.error_message = "failed", e.code, e.message[:500]
        audit.record(db, f"{kind}.email_failed", request=request, user=auth.user, entity_type=kind, entity_id=doc.id,
                     details={"code": doc.code, "to": to, "cc": cc, "error": e.code})
        db.commit()
        raise problem(502, e.code, e.message) from None
    row.status, row.sent_at = "sent", now_utc()
    audit.record(db, f"{kind}.emailed", request=request, user=auth.user, entity_type=kind, entity_id=doc.id,
                 details={"code": doc.code, "to": to, "cc": cc, "copy_to_me": bool(bcc), "subject": body.subject})
    return {"to": to, "cc": cc, "copy_to": bcc[0] if bcc else None}


# ---------- endpoints ----------

router = APIRouter(tags=["documents by email"])


def _quotation(db: Session, quotation_id: str) -> Quotation:
    from app.api.v1.quotations import get_or_404

    q = get_or_404(db, quotation_id)
    if q.status not in ("draft", "sent"):
        raise problem(409, "status_not_allowed", f"A {q.status} quotation isn't sent again: make a copy")
    if not q.items or q.total <= 0:
        raise problem(422, "empty_quotation", "Add at least one line with a price before sending", "items")
    return q


def _invoice(db: Session, invoice_id: str) -> Invoice:
    from app.api.v1.invoices import get_or_404

    inv = get_or_404(db, invoice_id)
    if inv.status != "issued":
        raise problem(409, "not_issued", "Issue the invoice before sending it")
    return inv


@router.get("/quotations/{quotation_id}/email-draft", summary="The send dialog's starting point and how the quotation looks in the email")
def quotation_email_draft(quotation_id: str, request: Request, auth: AuthContext = Depends(require_permission("quotations.manage")),
                          db: Session = Depends(get_db)) -> dict:
    return draft(_quotation(db, quotation_id), auth, request.app.state.settings)


@router.post("/quotations/{quotation_id}/email", summary="Send the quotation to the client (after confirming); a draft becomes sent")
def email_quotation(quotation_id: str, body: SendIn, request: Request, auth: AuthContext = Depends(require_permission("quotations.manage")),
                    db: Session = Depends(get_db)) -> dict:
    from app.api.v1.quotations import detail

    q = _quotation(db, quotation_id)
    sent = send_document(db, request, auth, request.app.state.settings, q, "quotation", body)
    if q.status == "draft":  # it really went out: now it's sent, and stays as the client received it
        q.status, q.sent_at = "sent", now_utc()
        audit.record(db, "quotation.sent", request=request, user=auth.user, entity_type="quotation", entity_id=q.id,
                     details={"code": q.code, "old": "draft", "new": "sent", "by_email": True, "customer": q.customer_name,
                              "total": str(q.total), "currency": q.currency})
    db.commit()
    db.refresh(q)
    return {"sent": sent, "quotation": detail(db, q)}


@router.get("/invoices/{invoice_id}/email-draft", summary="The send dialog's starting point and how the invoice looks in the email")
def invoice_email_draft(invoice_id: str, request: Request, auth: AuthContext = Depends(require_permission("invoices.manage")),
                        db: Session = Depends(get_db)) -> dict:
    return draft(_invoice(db, invoice_id), auth, request.app.state.settings)


@router.post("/invoices/{invoice_id}/email", summary="Send the invoice to the client (after confirming)")
def email_invoice(invoice_id: str, body: SendIn, request: Request, auth: AuthContext = Depends(require_permission("invoices.manage")),
                  db: Session = Depends(get_db)) -> dict:
    from app.api.v1.invoices import detail

    inv = _invoice(db, invoice_id)
    sent = send_document(db, request, auth, request.app.state.settings, inv, "invoice", body)
    db.commit()
    db.refresh(inv)
    return {"sent": sent, "invoice": detail(db, inv)}
