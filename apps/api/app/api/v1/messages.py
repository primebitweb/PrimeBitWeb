"""Messages to leads and clients by AI employees (Phase 13.2).

  GET   /messages                       messages (filters: status, kind, lead / client / invoice / project)
  GET   /messages/{id}                  one message
  POST  /messages                       ask the right employee to write one (background, uses AI)        agents.run + the record's manage
  POST  /messages/bulk                  first messages to several leads (a campaign's, say)               agents.run + leads.manage
  POST  /messages/{id}/send             approve (with your edits, if any) and send now                    approvals.decide
  POST  /messages/{id}/reject           reject with a reason                                              approvals.decide
  POST  /messages/{id}/whatsapp-sent    Phase 15.1: I sent this WhatsApp message myself (with my edits)   approvals.decide
  GET   /agents/{key}/messaging         what this employee may send, and how                              agents.read
  PUT   /agents/{key}/messaging         off / with my approval / automatically within a daily limit       agents.manage (+ approvals.decide for auto)
  PUT   /agents/{key}/follow-ups        Phase 15.3: automatic follow-ups (on, after how many days, how many) agents.manage
"""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.clients import problem, user_ref
from app.core import messaging as mg
from app.core.approvals import ApprovalError, cancel, create_request, decide, expire_due
from app.core.deps import AuthContext, get_db, require_permission
from app.models import Agent, ApprovalRequest, Client, InboundEmail, Invoice, Lead, OutboundMessage, Project, User

router = APIRouter(tags=["messages"])
READ = require_permission("approvals.read")
RUN = require_permission("agents.run")
DECIDE = require_permission("approvals.decide")
AGENTS_READ = require_permission("agents.read")
AGENTS_MANAGE = require_permission("agents.manage")
MANAGE_FOR = {"lead": "leads.manage", "client": "clients.manage", "invoice": "invoices.manage", "project": "projects.manage"}
MAX_BULK = 50


def _engine(request: Request):
    from app.core.database import get_engine

    return get_engine(request.app.state.settings.database_url)


def _fail(e: mg.MessageError):
    return problem(e.status, e.code, e.message)


def out(db: Session, m: OutboundMessage, cache: dict | None = None, settings=None) -> dict[str, Any]:
    cache = cache if cache is not None else {}

    def get(model, i):
        if i is None:
            return None
        key = (model.__name__, i)
        if key not in cache:
            cache[key] = db.get(model, i)
        return cache[key]

    a = get(Agent, m.agent_id)
    r = get(ApprovalRequest, m.approval_id)
    target = None
    if m.lead_id and (x := get(Lead, m.lead_id)):
        target = {"type": "lead", "id": str(x.id), "name": x.name, "link": f"/leads/{x.id}"}
    elif m.client_id and (x := get(Client, m.client_id)):
        target = {"type": "client", "id": str(x.id), "name": x.name, "link": f"/clients/{x.id}"}
    elif m.invoice_id and (x := get(Invoice, m.invoice_id)):
        target = {"type": "invoice", "id": str(x.id), "name": f"{x.code} · {x.customer_name}", "link": f"/invoices/{x.id}"}
    elif m.project_id and (x := get(Project, m.project_id)):
        target = {"type": "project", "id": str(x.id), "name": x.name, "link": f"/projects/{x.id}"}
    decider = get(User, m.decided_by_user_id)
    return {
        "id": str(m.id), "code": m.code, "kind": m.kind, "status": m.status, "auto": m.auto, "scheduled": m.scheduled,
        "agent": {"key": a.key, "name": a.name, "name_ar": a.name_ar} if a else None, "target": target,
        "channel": m.channel, "to_email": m.to_email, "to_phone": m.to_phone, "to_name": m.to_name,
        "whatsapp_url": mg.whatsapp_link(settings, m) if settings is not None and m.status == "ready" else None,
        "whatsapp_footer": mg.footer(settings, m) if settings is not None and m.channel == "whatsapp" else None, "language": m.language, "instructions": m.instructions,
        "subject": m.subject, "body": m.body, "notes": m.notes, "error_code": m.error_code, "error_message": m.error_message,
        "approval": {"id": str(r.id), "code": r.code, "status": r.status, "expires_at": r.expires_at, "note": r.decision_note} if r else None,
        "decided_by": user_ref(decider).model_dump() if decider else None,
        "created_at": m.created_at, "drafted_at": m.drafted_at, "sent_at": m.sent_at,
        "replies": [{"id": str(r.id), "kind": r.kind, "from_email": r.from_email, "subject": r.subject, "text": (r.body_text or "")[:1500],
                     "received_at": r.received_at}
                    for r in db.scalars(select(InboundEmail).where(InboundEmail.outbound_message_id == m.id)
                                        .order_by(InboundEmail.received_at.desc()).limit(3))] if m.channel == "email" and m.sent_at else [],
    }


@router.get("/messages", summary="Messages written by AI employees")
def list_messages(status: str | None = Query(None, max_length=20), kind: str | None = Query(None, max_length=20),
                  lead_id: uuid.UUID | None = None, client_id: uuid.UUID | None = None, invoice_id: uuid.UUID | None = None,
                  project_id: uuid.UUID | None = None, channel: Literal["email", "whatsapp"] | None = None,
                  limit: int = Query(100, ge=1, le=200), *, request: Request,
                  _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    expire_due(db)
    mg.sync_expired(db)
    db.commit()
    q = select(OutboundMessage)
    if status == "open":
        q = q.where(OutboundMessage.status.in_(mg.OPEN + ("draft_failed", "send_failed")))
    elif status:
        q = q.where(OutboundMessage.status == status)
    if kind:
        q = q.where(OutboundMessage.kind == kind)
    if channel:
        q = q.where(OutboundMessage.channel == channel)
    for col, v in (("lead_id", lead_id), ("client_id", client_id), ("invoice_id", invoice_id), ("project_id", project_id)):
        if v:
            q = q.where(getattr(OutboundMessage, col) == v)
    cache: dict = {}
    s = request.app.state.settings
    return [out(db, m, cache, s) for m in db.scalars(q.order_by(OutboundMessage.created_at.desc()).limit(limit))]


def _get(db: Session, mid: uuid.UUID) -> OutboundMessage:
    m = db.get(OutboundMessage, mid)
    if m is None:
        raise problem(404, "message_not_found", "Message not found")
    return m


@router.get("/messages/{mid}", summary="One message")
def get_message(mid: uuid.UUID, request: Request, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict[str, Any]:
    expire_due(db)
    mg.sync_expired(db)
    db.commit()
    return out(db, _get(db, mid), settings=request.app.state.settings)


class MessageIn(BaseModel):
    kind: Literal["outreach", "follow_up", "support_reply", "payment_reminder", "delivery"]
    lead_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None
    invoice_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    instructions: str | None = Field(None, max_length=3000)
    channel: Literal["email", "whatsapp"] = "email"

    _s = field_validator("instructions", mode="before")(lambda cls, v: (v.strip() or None) if isinstance(v, str) else v)


def _check_ai(request: Request) -> None:
    if request.app.state.settings.ai_provider == "none":
        raise problem(409, "ai_not_configured", "No AI provider is configured (AI_PROVIDER in .env)")


@router.post("/messages", status_code=202, summary="Ask the right AI employee to write a message (in the background)")
def create_message(body: MessageIn, request: Request, auth: AuthContext = Depends(RUN), db: Session = Depends(get_db)) -> dict[str, Any]:
    target = {k: v for k, v in (("lead", body.lead_id), ("client", body.client_id), ("invoice", body.invoice_id), ("project", body.project_id)) if v}
    if len(target) == 1 and not auth.can(MANAGE_FOR[next(iter(target))]):
        raise problem(403, "forbidden", "You may not write to this record's contacts")
    _check_ai(request)
    try:
        m = mg.queue(db, request.app.state.settings, body.kind, auth.user, instructions=body.instructions, request=request,
                     channel=body.channel, lead_id=body.lead_id, client_id=body.client_id, invoice_id=body.invoice_id, project_id=body.project_id)
    except mg.MessageError as e:
        db.rollback()
        raise _fail(e) from None
    db.commit()
    mg.kick(_engine(request), request.app.state.settings)
    return out(db, m, settings=request.app.state.settings)


class BulkIn(BaseModel):
    lead_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_BULK)
    kind: Literal["outreach", "follow_up"] = "outreach"
    channel: Literal["email", "whatsapp"] = "email"


@router.post("/messages/bulk", status_code=202, summary="First messages (or follow-ups) to several leads")
def bulk(body: BulkIn, request: Request, auth: AuthContext = Depends(RUN), db: Session = Depends(get_db)) -> dict[str, Any]:
    if not auth.can("leads.manage"):
        raise problem(403, "forbidden", "You may not write to leads")
    _check_ai(request)
    s = request.app.state.settings
    queued, skipped = [], []
    for lid in dict.fromkeys(body.lead_ids):
        try:
            with db.begin_nested():
                m = mg.queue(db, s, body.kind, auth.user, request=request, channel=body.channel, lead_id=lid)
            queued.append(m.code)
        except mg.MessageError as e:
            if e.code in ("agent_not_available", "agent_cannot_send"):
                raise _fail(e) from None
            lead = db.get(Lead, lid)
            skipped.append({"lead_id": str(lid), "name": lead.name if lead else None, "reason": e.code})
    db.commit()
    if queued:
        mg.kick(_engine(request), s)
    return {"queued": len(queued), "codes": queued, "skipped": skipped}


class SendIn(BaseModel):
    subject: str | None = Field(None, min_length=1, max_length=200)
    body: str | None = Field(None, min_length=20, max_length=5000)


@router.post("/messages/{mid}/send", summary="Approve and send now (with your edits, if any)")
def send_now(mid: uuid.UUID, body: SendIn, request: Request, auth: AuthContext = Depends(DECIDE), db: Session = Depends(get_db)) -> dict[str, Any]:
    s = request.app.state.settings
    m = _get(db, mid)
    expire_due(db)
    mg.sync_expired(db)
    if m.channel != "email" or m.status not in ("pending_approval", "send_failed"):
        raise problem(409, "message_not_waiting", "This message is not waiting to be sent")
    r = db.get(ApprovalRequest, m.approval_id) if m.approval_id else None
    edited = (body.subject is not None and body.subject.strip() != m.subject) or (body.body is not None and body.body.strip() != m.body)
    try:
        if edited:
            # what was approved must be what goes out: the edited message gets its own request, approved by you
            if r is not None and r.status in ("pending", "approved"):
                cancel(db, r, user=auth.user, note="Edited before sending")
            m.subject = body.subject.strip() if body.subject is not None else m.subject
            m.body = body.body.strip() if body.body is not None else m.body
            agent = db.get(Agent, m.agent_id)
            r = create_request(db, action="email.send", title=f"{agent.name if agent else 'AI'} → {m.to_email}: {m.subject}"[:200],
                               payload=mg.payload(m), requested_by_user=auth.user, related=("message", m.id), request=request)
            m.approval_id = r.id
        if r is None:
            raise problem(409, "not_approved", "This message has no approval")
        if r.status == "pending":
            decide(db, r, approve=True, user=auth.user, note=None, request=request)
        db.commit()   # the approval is kept even if the mail server refuses (then "send again" uses it)
    except ApprovalError as e:
        db.commit()
        raise problem(e.status, e.code, e.message) from None
    try:
        mg.deliver(db, s, m, executor=f"approved by {auth.user.email}", user=auth.user)
    except mg.MessageError as e:
        raise _fail(e) from None
    db.refresh(m)
    if m.status == "send_failed":
        raise problem(502, m.error_code or "send_failed", m.error_message or "The email was not sent")
    return out(db, m, settings=s)


class RejectIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)


@router.post("/messages/{mid}/reject", summary="Reject with a reason")
def reject(mid: uuid.UUID, body: RejectIn, request: Request, auth: AuthContext = Depends(DECIDE), db: Session = Depends(get_db)) -> dict[str, Any]:
    m = _get(db, mid)
    if m.status not in ("pending_approval", "ready", "send_failed", "draft_failed", "queued"):
        raise problem(409, "message_not_waiting", "This message is not waiting")
    r = db.get(ApprovalRequest, m.approval_id) if m.approval_id else None
    try:
        if r is not None and r.status == "pending":
            decide(db, r, approve=False, user=auth.user, note=body.note, request=request)
        elif r is not None and r.status == "approved":
            cancel(db, r, user=auth.user, note=body.note, request=request)
    except ApprovalError as e:
        db.commit()
        raise problem(e.status, e.code, e.message) from None
    m.status, m.decided_by_user_id = "rejected", auth.user.id
    from app.core import audit

    audit.record(db, "message.rejected", request=request, user=auth.user, entity_type="message", entity_id=m.id,
                 details={"code": m.code, "note": body.note})
    db.commit()
    return out(db, m, settings=request.app.state.settings)


class WhatsAppSentIn(BaseModel):
    body: str | None = Field(None, min_length=20, max_length=2000)


@router.post("/messages/{mid}/whatsapp-sent", summary="I sent this WhatsApp message myself (with my edits, if any)")
def whatsapp_sent(mid: uuid.UUID, body: WhatsAppSentIn, request: Request, auth: AuthContext = Depends(DECIDE),
                  db: Session = Depends(get_db)) -> dict[str, Any]:
    m = _get(db, mid)
    try:
        mg.mark_whatsapp_sent(db, request.app.state.settings, m, auth.user, body=body.body, request=request)
    except mg.MessageError as e:
        raise _fail(e) from None
    return out(db, m, settings=request.app.state.settings)


# ---------- what an employee may send ----------

def _agent(db: Session, key: str) -> Agent:
    a = db.scalar(select(Agent).where(Agent.key == key))
    if a is None:
        raise problem(404, "agent_not_found", "AI employee not found")
    return a


def messaging_out(db: Session, a: Agent, request: Request) -> dict[str, Any]:
    st = mg.setting(a)
    by = db.get(User, uuid.UUID(st["auto_by"])) if st["auto_by"] else None
    f = st.pop("follow_ups")
    fby = db.get(User, uuid.UUID(f["by"])) if f.get("by") else None
    st["follow_ups"] = {"on": f["on"], "after_days": f["after_days"], "max": f["max"], "by": user_ref(fby).model_dump() if fby else None,
                        "available": "follow_up" in mg.AGENT_KINDS.get(a.key, []),
                        "due_now": _due_count(db) if "follow_up" in mg.AGENT_KINDS.get(a.key, []) else 0}
    return {**st, "auto_by": user_ref(by).model_dump() if by else None, "kinds": mg.AGENT_KINDS.get(a.key, []),
            "sent_auto_today": mg.sent_auto_today(db, request.app.state.settings, a),
            "email_configured": request.app.state.settings.email_configured}


def _due_count(db: Session) -> int:
    """Leads written to that didn't answer and whose follow-up date has come."""
    from datetime import datetime, timezone

    from sqlalchemy import exists, func

    sent = exists().where(OutboundMessage.lead_id == Lead.id, OutboundMessage.status == "sent", OutboundMessage.kind.in_(("outreach", "follow_up")))
    return db.scalar(select(func.count()).select_from(Lead).where(Lead.stage == "contacted", Lead.next_follow_up_at <= datetime.now(timezone.utc), sent)) or 0


@router.get("/agents/{key}/messaging", summary="What this AI employee may send, and how")
def get_messaging(key: str, request: Request, _: AuthContext = Depends(AGENTS_READ), db: Session = Depends(get_db)) -> dict[str, Any]:
    return messaging_out(db, _agent(db, key), request)


class MessagingIn(BaseModel):
    mode: Literal["off", "approval", "auto"]
    daily_limit: int = Field(mg.DEFAULT_DAILY_LIMIT, ge=1, le=mg.MAX_DAILY_LIMIT)
    confirm_auto: bool = False


@router.put("/agents/{key}/messaging", summary="Off / with my approval / automatically within a daily limit")
def set_messaging(key: str, body: MessagingIn, request: Request, auth: AuthContext = Depends(AGENTS_MANAGE), db: Session = Depends(get_db)) -> dict[str, Any]:
    a = _agent(db, key)
    if body.mode != "off" and a.key not in mg.AGENT_KINDS:
        raise problem(422, "agent_has_no_messages", "This AI employee's job has no messages to send")
    if body.mode == "auto":
        if not auth.can("approvals.decide"):
            raise problem(403, "forbidden", "Only someone who approves requests can let an employee send by itself")
        if not body.confirm_auto:
            raise problem(422, "confirm_required", "Confirm that this employee may send without asking you each time", "confirm_auto")
    mg.set_mode(db, a, body.mode, body.daily_limit, auth.user, request)
    db.commit()
    return messaging_out(db, a, request)


class FollowUpsIn(BaseModel):
    on: bool
    after_days: int = Field(4, ge=1, le=30)
    max: int = Field(2, ge=1, le=3)


@router.put("/agents/{key}/follow-ups", summary="Automatic follow-ups to leads who didn't answer")
def set_follow_ups(key: str, body: FollowUpsIn, request: Request, auth: AuthContext = Depends(AGENTS_MANAGE),
                   db: Session = Depends(get_db)) -> dict[str, Any]:
    a = _agent(db, key)
    if "follow_up" not in mg.AGENT_KINDS.get(a.key, []):
        raise problem(422, "agent_has_no_follow_ups", "This AI employee doesn't write follow-ups")
    mg.set_follow_ups(db, a, body.on, body.after_days, body.max, auth.user, request)
    db.commit()
    mg._schedule_last.clear()   # look for due follow-ups on the worker's next tick
    return messaging_out(db, a, request)
