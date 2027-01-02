"""Replies in the company inbox (Phase 15.2).

  GET   /inbox            emails kept from the inbox: replies, «إلغاء» answers, auto-replies, bounces   approvals.read
  GET   /inbox/status     is reading on, when it last checked, the last problem                         approvals.read
  POST  /inbox/check      check now                                                                      approvals.decide
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.clients import problem
from app.core import inbox
from app.core.approvals import get_controls
from app.core.deps import AuthContext, get_db, require_permission
from app.models import Client, InboundEmail, Lead, OutboundMessage

router = APIRouter(tags=["inbox"])
READ = require_permission("approvals.read")
DECIDE = require_permission("approvals.decide")


def inbound_out(db: Session, r: InboundEmail, cache: dict | None = None) -> dict[str, Any]:
    cache = cache if cache is not None else {}

    def get(model, i):
        if i is None:
            return None
        if (model.__name__, i) not in cache:
            cache[(model.__name__, i)] = db.get(model, i)
        return cache[(model.__name__, i)]

    lead, client, m = get(Lead, r.lead_id), get(Client, r.client_id), get(OutboundMessage, r.outbound_message_id)
    target = ({"type": "lead", "id": str(lead.id), "name": lead.name, "link": f"/leads/{lead.id}"} if lead else
              {"type": "client", "id": str(client.id), "name": client.name, "link": f"/clients/{client.id}"} if client else None)
    return {"id": str(r.id), "kind": r.kind, "from_email": r.from_email, "from_name": r.from_name, "subject": r.subject,
            "text": r.body_text, "received_at": r.received_at, "target": target,
            "message": {"id": str(m.id), "code": m.code, "subject": m.subject} if m else None}


@router.get("/inbox", summary="Replies, opt-outs, auto-replies and bounces from the inbox")
def list_inbox(kind: Literal["reply", "unsubscribe", "auto_reply", "bounce"] | None = None, lead_id: uuid.UUID | None = None,
               client_id: uuid.UUID | None = None, message_id: uuid.UUID | None = None, limit: int = Query(100, ge=1, le=200),
               _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    q = select(InboundEmail)
    if kind:
        q = q.where(InboundEmail.kind == kind)
    for col, v in (("lead_id", lead_id), ("client_id", client_id), ("outbound_message_id", message_id)):
        if v:
            q = q.where(getattr(InboundEmail, col) == v)
    cache: dict = {}
    return [inbound_out(db, r, cache) for r in db.scalars(q.order_by(InboundEmail.received_at.desc()).limit(limit))]


def status_out(db: Session, request: Request) -> dict[str, Any]:
    s = request.app.state.settings
    c = get_controls(db)
    week = datetime.now(timezone.utc) - timedelta(days=7)
    counts = dict(db.execute(select(InboundEmail.kind, func.count()).where(InboundEmail.received_at >= week).group_by(InboundEmail.kind)).all())
    return {"enabled": s.inbox_read, "configured": s.inbox_configured, "server": s.imap_server or None, "user": s.imap_user or None,
            "folder": s.imap_folder, "poll_minutes": s.inbox_poll_minutes, "checked_at": c.inbox_checked_at, "error": c.inbox_error,
            "last_7_days": {k: counts.get(k, 0) for k in ("reply", "unsubscribe", "auto_reply", "bounce")}}


@router.get("/inbox/status", summary="Is reading the inbox on, and how did the last check go")
def inbox_status(request: Request, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict[str, Any]:
    return status_out(db, request)


@router.post("/inbox/check", summary="Check the inbox now")
def check_now(request: Request, _: AuthContext = Depends(DECIDE), db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.core.database import get_engine

    s = request.app.state.settings
    if not s.inbox_read:
        raise problem(409, "inbox_off", "Reading the inbox is off (INBOX_READ=true in .env)")
    if not s.inbox_configured:
        raise problem(409, "inbox_not_configured", "Reading the inbox isn't set up (SMTP or IMAP account in .env)")
    try:
        result = inbox.check(get_engine(s.database_url), s)
    except inbox.InboxError as e:
        raise problem(502, e.code, e.message) from None
    db.expire_all()
    return {**status_out(db, request), "result": result}
