"""Approval queue and emergency stop.

Read: approvals.read · Ask: approvals.request · Approve / reject: approvals.decide ·
Emergency stop: agents.control. Cancel: the person who asked, or someone with approvals.decide.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.ai.policy import ACTION_RISK, APPROVAL_ACTIONS, WORKFLOW_ACTIONS
from app.api.v1.clients import UserRef, problem, user_ref
from app.core.approvals import ApprovalError, cancel, create_request, decide, emergency_state, expire_due, set_emergency_stop
from app.core.deps import AuthContext, get_auth, get_db, require_permission
from app.models import Agent, ApprovalRequest, Client, Lead, OutboundMessage, Project, Task, User

router = APIRouter(tags=["approvals"])

READ = require_permission("approvals.read")
REQUEST = require_permission("approvals.request")
DECIDE = require_permission("approvals.decide")
CONTROL = require_permission("agents.control")

Action = Literal["email.send", "client.contact", "social.publish", "proposal.send", "payment.make", "website.modify", "data.delete", "team.announce"]
RelatedType = Literal["lead", "client", "project", "task"]
RELATED_MODELS = {"lead": (Lead, "name"), "client": (Client, "name"), "project": (Project, "name"), "task": (Task, "title"),
                  "message": (OutboundMessage, "subject")}   # message: Phase 13.2 (not chosen by people)
MONEY_ACTIONS = ("payment.make", "proposal.send")
assert set(Action.__args__) == set(APPROVAL_ACTIONS)


def _after_message(db: Session, r, request: Request, auth: AuthContext) -> None:
    """Phase 13.2: an approved message is sent right away; a rejected or withdrawn one stops."""
    if r.related_type == "message":
        from app.core.messaging import on_decided

        on_decided(db, request.app.state.settings, r, auth.user)


def raise_api(e: ApprovalError):
    raise problem(e.status, e.code, e.message, e.field) from None


# ---------- schemas ----------

class AgentRef(BaseModel):
    id: str
    key: str
    name: str


class RelatedRef(BaseModel):
    type: str
    id: str
    name: str | None


class ApprovalItem(BaseModel):
    id: str
    code: str
    action: str
    risk: str
    title: str
    status: str
    requested_by_user: UserRef | None
    requested_by_agent: AgentRef | None
    requested_by_workflow: dict[str, str] | None = None  # {run_id, code, name}: an approval checkpoint of a workflow run
    related: RelatedRef | None
    expires_at: datetime
    created_at: datetime
    decided_at: datetime | None


class ApprovalDetail(ApprovalItem):
    payload: dict[str, Any]
    payload_hash: str
    decided_by: UserRef | None
    decision_note: str | None
    executed_at: datetime | None
    execution_note: str | None


class ApprovalPage(BaseModel):
    items: list[ApprovalItem]
    total: int
    limit: int
    offset: int


class ApprovalCreate(BaseModel):
    action: Action
    title: str = Field(min_length=1, max_length=200)
    target: str = Field(min_length=1, max_length=500, description="Who or what it is for: an email address, a client, a URL…")
    content: str = Field(min_length=1, max_length=10000, description="Exactly what will be sent, published, paid or changed")
    amount: Decimal | None = Field(None, gt=0, le=Decimal("9999999999.99"), decimal_places=2)
    currency: Literal["EGP", "USD", "EUR", "SAR", "AED", "KWD", "QAR", "GBP"] | None = None
    related_type: RelatedType | None = None
    related_id: uuid.UUID | None = None
    expires_in_hours: int = Field(72, ge=1, le=720)

    _strip = field_validator("title", "target", "content", mode="before")(lambda cls, v: v.strip() if isinstance(v, str) else v)


class DecisionBody(BaseModel):
    note: str | None = Field(None, max_length=1000)


class EmergencyBody(BaseModel):
    active: bool
    reason: str | None = Field(None, max_length=500)


# ---------- helpers ----------

def related_name(db: Session, rtype: str | None, rid: uuid.UUID | None) -> RelatedRef | None:
    if not rtype or not rid:
        return None
    model, field = RELATED_MODELS[rtype]
    obj = db.get(model, rid)
    return RelatedRef(type=rtype, id=str(rid), name=getattr(obj, field) if obj else None)


def _workflow_ref(db: Session, run_id) -> dict[str, str] | None:
    if not run_id:
        return None
    from app.models import WorkflowRun

    run = db.get(WorkflowRun, run_id)
    return {"run_id": str(run.id), "code": run.code, "name": run.workflow_name} if run else None


def item(db: Session, r: ApprovalRequest, users: dict, agents: dict) -> dict[str, Any]:
    agent = agents.get(r.requested_by_agent_id) if r.requested_by_agent_id else None
    return dict(
        id=str(r.id), code=r.code, action=r.action, risk=r.risk, title=r.title, status=r.status,
        requested_by_user=user_ref(users.get(r.requested_by_user_id)) if r.requested_by_user_id else None,
        requested_by_agent=AgentRef(id=str(agent.id), key=agent.key, name=agent.name) if agent else None,
        requested_by_workflow=_workflow_ref(db, r.workflow_run_id),
        related=related_name(db, r.related_type, r.related_id), expires_at=r.expires_at, created_at=r.created_at, decided_at=r.decided_at,
    )


def lookups(db: Session, rows: list[ApprovalRequest]) -> tuple[dict, dict]:
    uids = {x for r in rows for x in (r.requested_by_user_id, r.decided_by_user_id) if x}
    aids = {r.requested_by_agent_id for r in rows if r.requested_by_agent_id}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uids)))} if uids else {}
    agents = {a.id: a for a in db.scalars(select(Agent).where(Agent.id.in_(aids)))} if aids else {}
    return users, agents


def detail(db: Session, r: ApprovalRequest) -> dict[str, Any]:
    users, agents = lookups(db, [r])
    return {
        **item(db, r, users, agents),
        "payload": r.payload, "payload_hash": r.payload_hash,
        "decided_by": user_ref(users.get(r.decided_by_user_id)) if r.decided_by_user_id else None,
        "decision_note": r.decision_note, "executed_at": r.executed_at, "execution_note": r.execution_note,
    }


def get_or_404(db: Session, approval_id: str) -> ApprovalRequest:
    try:
        aid = uuid.UUID(approval_id)
    except ValueError:
        raise problem(404, "approval_not_found", "Approval request not found") from None
    r = db.get(ApprovalRequest, aid)
    if r is None:
        raise problem(404, "approval_not_found", "Approval request not found")
    return r


def summary_data(db: Session) -> dict[str, Any]:
    from datetime import timedelta

    from app.core.approvals import now_utc

    pending = select(ApprovalRequest).where(ApprovalRequest.status == "pending")
    rows = list(db.scalars(pending.order_by(ApprovalRequest.expires_at).limit(5)))
    users, agents = lookups(db, rows)
    count = db.scalar(select(func.count()).select_from(ApprovalRequest).where(ApprovalRequest.status == "pending")) or 0
    high = db.scalar(select(func.count()).select_from(ApprovalRequest).where(ApprovalRequest.status == "pending", ApprovalRequest.risk == "high")) or 0
    soon = db.scalar(select(func.count()).select_from(ApprovalRequest).where(
        ApprovalRequest.status == "pending", ApprovalRequest.expires_at <= now_utc() + timedelta(hours=24))) or 0
    return {"pending": count, "high_risk": high, "expiring_24h": soon, "next": [item(db, r, users, agents) for r in rows],
            "emergency_stop": emergency_state(db)}


# ---------- approvals ----------

@router.get("/approvals", response_model=ApprovalPage, summary="Approval queue")
def list_approvals(
    status: str | None = Query(None, max_length=80, description="One status or several separated by commas"),
    action: Action | None = None,
    mine: bool = False,
    q: str | None = Query(None, max_length=100),
    sort: Literal["expiring", "newest"] = "expiring",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    if expire_due(db):
        db.commit()
    conds = []
    if status:
        wanted = [s.strip() for s in status.split(",") if s.strip()]
        bad = [s for s in wanted if s not in ("pending", "approved", "rejected", "cancelled", "expired", "executed")]
        if bad:
            raise problem(422, "invalid_status", f"Unknown status: {', '.join(bad)}", "status")
        conds.append(ApprovalRequest.status.in_(wanted))
    if action:
        conds.append(ApprovalRequest.action == action)
    if mine:
        conds.append(ApprovalRequest.requested_by_user_id == auth.user.id)
    if q and q.strip():
        t = q.strip()
        num = t.upper().removeprefix("APR-").lstrip("0")
        conds.append(or_(func.lower(ApprovalRequest.title).like(f"%{t.lower()}%"), *([ApprovalRequest.number == int(num)] if num.isdigit() else [])))
    total = db.scalar(select(func.count()).select_from(ApprovalRequest).where(*conds)) or 0
    from sqlalchemy import case

    pending_first = case((ApprovalRequest.status == "pending", 0), else_=1)
    order = (pending_first, ApprovalRequest.expires_at, ApprovalRequest.number) if sort == "expiring" else (ApprovalRequest.created_at.desc(), ApprovalRequest.number)
    rows = list(db.scalars(select(ApprovalRequest).where(*conds).order_by(*order).limit(limit).offset(offset)))
    users, agents = lookups(db, rows)
    return {"items": [item(db, r, users, agents) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/approvals/catalog", summary="Actions that need approval and their risk")
def catalog(_: AuthContext = Depends(READ)) -> dict:
    return {"actions": [{"key": a, "risk": ACTION_RISK[a], "money": a in MONEY_ACTIONS, "workflow_only": a in WORKFLOW_ACTIONS} for a in APPROVAL_ACTIONS],
            "default_expiry_hours": 72, "max_expiry_hours": 720}


@router.get("/approvals/summary", summary="Pending approvals and the emergency stop")
def summary(_: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    if expire_due(db):
        db.commit()
    return summary_data(db)


@router.get("/approvals/{approval_id}", response_model=ApprovalDetail, summary="Approval request with its exact payload")
def get_approval(approval_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    if expire_due(db):
        db.commit()
    return detail(db, get_or_404(db, approval_id))


@router.post("/approvals", response_model=ApprovalDetail, status_code=201, summary="Ask for approval of an external action")
def request_approval(body: ApprovalCreate, request: Request, auth: AuthContext = Depends(REQUEST), db: Session = Depends(get_db)) -> dict:
    if not body.title or not body.target or not body.content:
        raise problem(422, "required", "Title, target and content are required")
    if body.action == "payment.make" and (body.amount is None or body.currency is None):
        raise problem(422, "amount_required", "A payment needs an amount and a currency", "amount")
    if body.amount is not None and body.action not in MONEY_ACTIONS:
        raise problem(422, "amount_not_allowed", "An amount only belongs to payments and proposals", "amount")
    if (body.amount is None) != (body.currency is None):
        raise problem(422, "amount_required", "Give both the amount and the currency", "amount")
    if (body.related_type is None) != (body.related_id is None):
        raise problem(422, "invalid_related", "Give both the related type and id", "related_id")
    if body.related_type:
        model, _ = RELATED_MODELS[body.related_type]
        if db.get(model, body.related_id) is None:
            raise problem(422, "invalid_related", "The related record does not exist", "related_id")
    payload: dict[str, Any] = {"target": body.target, "content": body.content}
    if body.amount is not None:
        payload["amount"] = str(body.amount.quantize(Decimal("0.01")))
        payload["currency"] = body.currency
    try:
        r = create_request(db, action=body.action, title=body.title, payload=payload, requested_by_user=auth.user,
                           related=(body.related_type, body.related_id) if body.related_type else None,
                           expires_in_hours=body.expires_in_hours, request=request)
    except ApprovalError as e:
        raise_api(e)
    db.commit()
    db.refresh(r)
    return detail(db, r)


@router.post("/approvals/{approval_id}/approve", response_model=ApprovalDetail, summary="Approve (not possible during an emergency stop)")
def approve(approval_id: str, body: DecisionBody, request: Request, auth: AuthContext = Depends(DECIDE), db: Session = Depends(get_db)) -> dict:
    r = get_or_404(db, approval_id)
    try:
        decide(db, r, approve=True, user=auth.user, note=body.note, request=request)
    except ApprovalError as e:
        db.commit()  # keep any expiry that was just recorded
        raise_api(e)
    db.commit()
    _after_message(db, r, request, auth)
    db.refresh(r)
    return detail(db, r)


@router.post("/approvals/{approval_id}/reject", response_model=ApprovalDetail, summary="Reject with a reason")
def reject(approval_id: str, body: DecisionBody, request: Request, auth: AuthContext = Depends(DECIDE), db: Session = Depends(get_db)) -> dict:
    r = get_or_404(db, approval_id)
    try:
        decide(db, r, approve=False, user=auth.user, note=body.note, request=request)
    except ApprovalError as e:
        db.commit()
        raise_api(e)
    db.commit()
    _after_message(db, r, request, auth)
    db.refresh(r)
    return detail(db, r)


@router.post("/approvals/{approval_id}/cancel", response_model=ApprovalDetail, summary="Withdraw a pending or approved (unused) request")
def cancel_request(approval_id: str, body: DecisionBody, request: Request, auth: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    r = get_or_404(db, approval_id)
    if not (auth.can("approvals.decide") or (r.requested_by_user_id == auth.user.id and auth.can("approvals.request"))):
        raise problem(403, "forbidden", "Only the person who asked or an approver can cancel this request")
    try:
        cancel(db, r, user=auth.user, note=body.note, request=request)
    except ApprovalError as e:
        db.commit()
        raise_api(e)
    db.commit()
    _after_message(db, r, request, auth)
    db.refresh(r)
    return detail(db, r)


# ---------- emergency stop ----------

@router.get("/system/emergency-stop", summary="Is the emergency stop on? (any signed-in user)")
def get_emergency(_: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> dict:
    return emergency_state(db)


@router.post("/system/emergency-stop", summary="Turn the emergency stop on (with a reason) or off")
def post_emergency(body: EmergencyBody, request: Request, auth: AuthContext = Depends(CONTROL), db: Session = Depends(get_db)) -> dict:
    try:
        set_emergency_stop(db, active=body.active, reason=body.reason, user=auth.user, request=request)
    except ApprovalError as e:
        raise_api(e)
    db.commit()
    return emergency_state(db)
