"""CRM leads: list, pipeline summary, detail, create, update, delete, activity log, convert to client.

Read: leads.read · Change: leads.manage · Convert: leads.manage + clients.manage.
Nothing here contacts anyone: activities are what a person records after doing it.
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AwareDatetime, BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.v1.clients import (
    NOTES_PREVIEW,
    Source,
    UserRef,
    _blank_to_none,
    check_owner,
    check_unique,
    clean_phone,
    clean_website,
    commit_or_conflict,
    problem,
    user_ref,
)
from app.api.v1.clients import snapshot as client_snapshot
from app.core import audit
from app.core.config import get_settings
from app.core.deps import AuthContext, get_db, require_permission
from app.core.leadkeys import dnc_matches, dnc_values, domain_of, duplicates
from app.core.phone import phone_digits_for_search
from app.models import CLOSED_STAGES, LEAD_STAGES, OPEN_STAGES, Agent, Client, DoNotContact, Lead, LeadActivity, LeadFinding, User

router = APIRouter(prefix="/leads", tags=["leads"])

READ = require_permission("leads.read")
MANAGE = require_permission("leads.manage")

Stage = Literal["new", "researching", "qualified", "contact_prepared", "contacted", "responded", "proposal", "negotiation",
                "won", "lost", "not_relevant"]
Priority = Literal["low", "normal", "high"]
Currency = Literal["EGP", "USD", "EUR", "SAR", "AED", "KWD", "QAR", "GBP"]
Kind = Literal["note", "call", "whatsapp", "email", "meeting"]
CLOSED = CLOSED_STAGES
MAX_VALUE = Decimal("9999999999.99")


# ---------- schemas ----------

class ClientRef(BaseModel):
    id: str
    name: str


class AgentRef(BaseModel):
    id: str
    name: str
    name_ar: str | None


class Match(BaseModel):
    id: str
    name: str
    stage: str
    matched: list[str]


class DncRef(BaseModel):
    id: str
    kind: str
    value: str
    reason: str | None


class LeadItem(BaseModel):
    id: str
    name: str
    contact_name: str | None
    email: str | None
    phone: str | None
    service: str | None
    source: str
    stage: str
    estimated_value: Decimal | None
    currency: str
    next_follow_up_at: datetime | None
    next_follow_up_note: str | None
    owner: UserRef | None
    converted_client: ClientRef | None
    created_at: datetime
    updated_at: datetime
    # Phase 11b
    industry: str | None
    priority: str
    score: int | None
    next_action: str | None


class LeadDetail(LeadItem):
    website: str | None
    country: str | None
    city: str | None
    lost_reason: str | None
    notes: str | None
    converted_at: datetime | None
    created_by: UserRef | None
    activities_count: int
    # Phase 11b
    domain: str | None
    score_reasons: list[dict[str, Any]]
    scored_at: datetime | None
    scored_by: str | None
    found_url: str | None
    found_at: datetime | None
    assigned_agent: AgentRef | None
    findings_count: int
    do_not_contact: list[DncRef]
    duplicates: list[Match]
    analysis: dict[str, Any] | None = None     # Phase 11b.2: last website analysis {summary, suggested}
    analyzed_at: datetime | None = None


class LeadPage(BaseModel):
    items: list[LeadItem]
    total: int
    limit: int
    offset: int


class ActivityItem(BaseModel):
    id: str
    kind: str
    body: str
    occurred_at: datetime
    created_by: UserRef | None
    created_at: datetime


class _LeadFields(BaseModel):
    contact_name: str | None = Field(None, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=30)
    phone_country: str | None = Field(None, pattern=r"^[A-Za-z]{2}$")
    website: str | None = Field(None, max_length=255)
    country: str | None = Field(None, max_length=80)
    city: str | None = Field(None, max_length=80)
    service: str | None = Field(None, max_length=200)
    estimated_value: Decimal | None = Field(None, ge=0, le=MAX_VALUE, decimal_places=2)
    lost_reason: str | None = Field(None, max_length=500)
    notes: str | None = Field(None, max_length=5000)
    next_follow_up_at: AwareDatetime | None = None
    next_follow_up_note: str | None = Field(None, max_length=300)
    owner_user_id: uuid.UUID | None = None
    # Phase 11b
    industry: str | None = Field(None, max_length=120)
    found_url: str | None = Field(None, max_length=500)
    found_at: AwareDatetime | None = None
    assigned_agent_id: uuid.UUID | None = None
    next_action: str | None = Field(None, max_length=300)

    _blank = field_validator(
        "contact_name", "email", "phone", "website", "country", "city", "service", "lost_reason", "notes", "next_follow_up_note",
        "industry", "found_url", "next_action", mode="before",
    )(lambda cls, v: _blank_to_none(v))


def _clean_name(v: Any) -> Any:
    return " ".join(v.split()) if isinstance(v, str) else v


class LeadCreate(_LeadFields):
    name: str = Field(min_length=1, max_length=200)
    source: Source = "other"
    stage: Stage = "new"
    currency: Currency = "EGP"
    priority: Priority = "normal"

    _name = field_validator("name", mode="before")(lambda cls, v: _clean_name(v))


class LeadUpdate(_LeadFields):
    name: str | None = Field(None, min_length=1, max_length=200)
    source: Source | None = None
    stage: Stage | None = None
    currency: Currency | None = None
    priority: Priority | None = None

    _name = field_validator("name", mode="before")(lambda cls, v: _clean_name(v))


class ActivityCreate(BaseModel):
    kind: Kind
    body: str = Field(min_length=1, max_length=5000)
    occurred_at: AwareDatetime | None = None

    _body = field_validator("body", mode="before")(lambda cls, v: v.strip() if isinstance(v, str) else v)


class ConvertBody(BaseModel):
    # Link to this existing client instead of creating a new one.
    client_id: uuid.UUID | None = None


# ---------- helpers ----------

def users_by_id(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, User]:
    ids = {i for i in ids if i}
    return {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def clients_by_id(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, Client]:
    ids = {i for i in ids if i}
    return {c.id: c for c in db.scalars(select(Client).where(Client.id.in_(ids)))} if ids else {}


def item(lead: Lead, users: dict, clients: dict) -> dict[str, Any]:
    client = clients.get(lead.converted_client_id) if lead.converted_client_id else None
    return dict(
        id=str(lead.id), name=lead.name, contact_name=lead.contact_name, email=lead.email, phone=lead.phone, service=lead.service,
        source=lead.source, stage=lead.stage, estimated_value=lead.estimated_value, currency=lead.currency,
        next_follow_up_at=lead.next_follow_up_at, next_follow_up_note=lead.next_follow_up_note,
        owner=user_ref(users.get(lead.owner_user_id)) if lead.owner_user_id else None,
        converted_client=ClientRef(id=str(client.id), name=client.name) if client else None,
        created_at=lead.created_at, updated_at=lead.updated_at,
        industry=lead.industry, priority=lead.priority, score=lead.score, next_action=lead.next_action,
    )


def detail(db: Session, lead: Lead) -> dict[str, Any]:
    users = users_by_id(db, {lead.owner_user_id, lead.created_by_user_id})
    clients = clients_by_id(db, {lead.converted_client_id})
    count = db.scalar(select(func.count()).select_from(LeadActivity).where(LeadActivity.lead_id == lead.id)) or 0
    findings = db.scalar(select(func.count()).select_from(LeadFinding).where(LeadFinding.lead_id == lead.id)) or 0
    agent = db.get(Agent, lead.assigned_agent_id) if lead.assigned_agent_id else None
    dnc = dnc_matches(db, email=lead.email, phone=lead.phone, domain=lead.domain)
    dups = duplicates(db, email=lead.email, phone=lead.phone, domain=lead.domain, exclude=lead.id)
    return {
        **item(lead, users, clients),
        "website": lead.website, "country": lead.country, "city": lead.city, "lost_reason": lead.lost_reason, "notes": lead.notes,
        "converted_at": lead.converted_at,
        "created_by": user_ref(users.get(lead.created_by_user_id)) if lead.created_by_user_id else None,
        "activities_count": count,
        "domain": lead.domain, "score_reasons": list(lead.score_reasons or []), "scored_at": lead.scored_at, "scored_by": lead.scored_by,
        "found_url": lead.found_url, "found_at": lead.found_at,
        "assigned_agent": AgentRef(id=str(agent.id), name=agent.name, name_ar=agent.name_ar) if agent else None,
        "findings_count": findings,
        "do_not_contact": [DncRef(id=str(d.id), kind=d.kind, value=d.value, reason=d.reason) for d in dnc],
        "duplicates": [Match(id=str(x.id), name=x.name, stage=x.stage, matched=m) for x, m in dups],
        "analysis": lead.analysis, "analyzed_at": lead.analyzed_at,
    }


def snapshot(lead: Lead) -> dict[str, Any]:
    notes = lead.notes
    if notes and len(notes) > NOTES_PREVIEW:
        notes = notes[:NOTES_PREVIEW] + "…"
    return {
        "name": lead.name, "contact_name": lead.contact_name, "email": lead.email, "phone": lead.phone, "website": lead.website,
        "country": lead.country, "city": lead.city, "service": lead.service, "source": lead.source, "stage": lead.stage,
        "estimated_value": str(lead.estimated_value) if lead.estimated_value is not None else None, "currency": lead.currency,
        "lost_reason": lead.lost_reason, "notes": notes,
        "next_follow_up_at": lead.next_follow_up_at.isoformat() if lead.next_follow_up_at else None,
        "next_follow_up_note": lead.next_follow_up_note,
        "owner_user_id": str(lead.owner_user_id) if lead.owner_user_id else None,
        "converted_client_id": str(lead.converted_client_id) if lead.converted_client_id else None,
        "industry": lead.industry, "priority": lead.priority, "found_url": lead.found_url,
        "found_at": lead.found_at.isoformat() if lead.found_at else None, "next_action": lead.next_action,
        "assigned_agent_id": str(lead.assigned_agent_id) if lead.assigned_agent_id else None,
    }


def get_or_404(db: Session, lead_id: str) -> Lead:
    try:
        lid = uuid.UUID(lead_id)
    except ValueError:
        raise problem(404, "lead_not_found", "Lead not found") from None
    lead = db.get(Lead, lid)
    if lead is None:
        raise problem(404, "lead_not_found", "Lead not found")
    return lead


def check_agent(db: Session, agent_id: uuid.UUID | None) -> None:
    if agent_id is not None and db.get(Agent, agent_id) is None:
        raise problem(422, "invalid_agent", "AI employee not found", "assigned_agent_id")


def refuse_duplicate(db: Session, lead: Lead) -> None:
    """No second lead for the same company: answer with the existing one(s) so the screen can open or merge them."""
    found = duplicates(db, email=lead.email, phone=lead.phone, domain=lead.domain, exclude=lead.id)
    if found:
        exc = problem(409, "duplicate_lead", "A lead with the same website, email or phone already exists")
        exc.detail["leads"] = [{"id": str(x.id), "name": x.name, "stage": x.stage, "matched": m} for x, m in found]
        raise exc


def clean_found_url(v: str | None) -> str | None:
    return clean_website(v)[:500] if v else None


def today_bounds(now: datetime) -> tuple[datetime, datetime]:
    """Start and end of 'today' in the company time zone, as aware datetimes."""
    tz = get_settings().company_tz
    local = now.astimezone(tz)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def apply_stage_rules(lead: Lead, extra: dict[str, Any]) -> None:
    """Closed leads (won / lost / not relevant) need no follow-up; only lost leads keep a reason."""
    if lead.stage != "lost":
        lead.lost_reason = None
    elif not lead.lost_reason:
        raise problem(422, "lost_reason_required", "Write why this lead was lost", "lost_reason")
    if lead.stage in CLOSED and lead.next_follow_up_at is not None:
        lead.next_follow_up_at = None
        lead.next_follow_up_note = None
        extra["follow_up_cleared"] = True


def pipeline_summary(db: Session) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    _, end_today = today_bounds(now)
    rows = db.execute(select(Lead.stage, Lead.currency, func.count(), func.sum(Lead.estimated_value)).group_by(Lead.stage, Lead.currency)).all()
    stages: dict[str, dict[str, Any]] = {s: {"count": 0, "value": {}} for s in LEAD_STAGES}
    for stage, currency, count, total in rows:
        stages[stage]["count"] += count
        if total:
            stages[stage]["value"][currency] = str(total)
    open_value: dict[str, Decimal] = {}
    for s in OPEN_STAGES:
        for cur, v in stages[s]["value"].items():
            open_value[cur] = open_value.get(cur, Decimal(0)) + Decimal(v)
    open_filter = Lead.stage.in_(OPEN_STAGES)
    overdue = db.scalar(select(func.count()).select_from(Lead).where(open_filter, Lead.next_follow_up_at < now)) or 0
    today = db.scalar(select(func.count()).select_from(Lead).where(open_filter, Lead.next_follow_up_at >= now, Lead.next_follow_up_at < end_today)) or 0
    due = db.scalars(
        select(Lead).where(open_filter, Lead.next_follow_up_at < end_today).order_by(Lead.next_follow_up_at).limit(5)
    ).all()
    return {
        "stages": stages,
        "open": sum(stages[s]["count"] for s in OPEN_STAGES),
        "open_value": {k: str(v) for k, v in open_value.items()},
        "follow_ups_overdue": overdue,
        "follow_ups_today": today,
        "due": [
            {"id": str(x.id), "name": x.name, "stage": x.stage, "next_follow_up_at": x.next_follow_up_at, "next_follow_up_note": x.next_follow_up_note}
            for x in due
        ],
        "timezone": get_settings().company_timezone,
    }


# ---------- endpoints ----------

@router.get("", response_model=LeadPage, summary="List leads")
def list_leads(
    q: str | None = Query(None, max_length=100),
    stage: str | None = Query(None, max_length=80, description="One stage or several separated by commas, or 'open'"),
    source: Source | None = None,
    owner: str | None = Query(None, description="A user id, or 'none'"),
    follow_up: Literal["overdue", "today", "week", "none"] | None = None,
    priority: Priority | None = None,
    industry: str | None = Query(None, max_length=120),
    min_score: int | None = Query(None, ge=0, le=100),
    sort: Literal["recent", "follow_up", "value", "name", "score"] = "recent",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    conds = []
    if stage:
        wanted = list(OPEN_STAGES) if stage == "open" else [s.strip() for s in stage.split(",") if s.strip()]
        bad = [s for s in wanted if s not in LEAD_STAGES]
        if bad:
            raise problem(422, "invalid_stage", f"Unknown stage: {', '.join(bad)}", "stage")
        conds.append(Lead.stage.in_(wanted))
    if source:
        conds.append(Lead.source == source)
    if priority:
        conds.append(Lead.priority == priority)
    if industry and industry.strip():
        conds.append(func.lower(Lead.industry).like(f"%{industry.strip().lower()}%"))
    if min_score is not None:
        conds.append(Lead.score >= min_score)
    if owner == "none":
        conds.append(Lead.owner_user_id.is_(None))
    elif owner:
        try:
            conds.append(Lead.owner_user_id == uuid.UUID(owner))
        except ValueError:
            raise problem(422, "invalid_owner", "Unknown account manager", "owner") from None
    if follow_up:
        now = datetime.now(timezone.utc)
        _, end_today = today_bounds(now)
        open_only = Lead.stage.in_(OPEN_STAGES)
        conds.append(
            {
                "overdue": open_only & (Lead.next_follow_up_at < now),
                "today": open_only & (Lead.next_follow_up_at >= now) & (Lead.next_follow_up_at < end_today),
                "week": open_only & (Lead.next_follow_up_at >= now) & (Lead.next_follow_up_at < now + timedelta(days=7)),
                "none": open_only & Lead.next_follow_up_at.is_(None),
            }[follow_up]
        )
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        digits = phone_digits_for_search(q)
        conds.append(
            or_(
                func.lower(Lead.name).like(like), func.lower(Lead.contact_name).like(like), func.lower(Lead.email).like(like),
                func.lower(Lead.service).like(like), func.lower(Lead.city).like(like),
                func.lower(Lead.industry).like(like), Lead.domain.like(like),
                *([Lead.phone.like(f"%{digits}%")] if digits else []),
            )
        )
    total = db.scalar(select(func.count()).select_from(Lead).where(*conds)) or 0
    order = {
        "recent": (Lead.created_at.desc(), Lead.id),
        "follow_up": (Lead.next_follow_up_at.asc().nulls_last(), Lead.created_at.desc(), Lead.id),
        "value": (Lead.estimated_value.desc().nulls_last(), Lead.created_at.desc(), Lead.id),
        "name": (func.lower(Lead.name), Lead.id),
        "score": (Lead.score.desc().nulls_last(), Lead.created_at.desc(), Lead.id),
    }[sort]
    rows = list(db.scalars(select(Lead).where(*conds).order_by(*order).limit(limit).offset(offset)))
    users = users_by_id(db, {r.owner_user_id for r in rows})
    clients = clients_by_id(db, {r.converted_client_id for r in rows})
    return {"items": [item(r, users, clients) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/summary", summary="Pipeline: leads and value per stage, follow-ups due")
def summary(_: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return pipeline_summary(db)


@router.get("/{lead_id}", response_model=LeadDetail, summary="Lead details")
def get_lead(lead_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return detail(db, get_or_404(db, lead_id))


@router.post("", response_model=LeadDetail, status_code=201, summary="Add a lead")
def create_lead(body: LeadCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    if not body.name:
        raise problem(422, "required", "name cannot be empty", "name")
    check_owner(db, body.owner_user_id)
    check_agent(db, body.assigned_agent_id)
    lead = Lead(
        name=body.name, contact_name=body.contact_name, email=body.email.lower() if body.email else None,
        phone=clean_phone(body.phone, body.phone_country), website=clean_website(body.website), country=body.country, city=body.city,
        service=body.service, source=body.source, stage=body.stage, estimated_value=body.estimated_value, currency=body.currency,
        lost_reason=body.lost_reason, notes=body.notes, next_follow_up_at=body.next_follow_up_at,
        next_follow_up_note=body.next_follow_up_note, owner_user_id=body.owner_user_id, created_by_user_id=auth.user.id,
        industry=body.industry, priority=body.priority, found_url=clean_found_url(body.found_url), found_at=body.found_at,
        assigned_agent_id=body.assigned_agent_id, next_action=body.next_action,
    )
    lead.domain = domain_of(lead.website)
    refuse_duplicate(db, lead)
    if body.stage == "won":
        raise problem(422, "convert_to_win", "Create the lead first, then mark it won by converting it to a client", "stage")
    apply_stage_rules(lead, {})
    db.add(lead)
    db.flush()
    db.refresh(lead)
    audit.record(db, "lead.created", request=request, user=auth.user, entity_type="lead", entity_id=lead.id, details=snapshot(lead))
    db.commit()
    db.refresh(lead)
    return detail(db, lead)


@router.patch("/{lead_id}", response_model=LeadDetail, summary="Update a lead")
def update_lead(lead_id: str, body: LeadUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    lead = get_or_404(db, lead_id)
    sent = body.model_fields_set
    for f in ("name", "source", "stage", "currency", "priority"):
        if f in sent and getattr(body, f) is None:
            raise problem(422, "required", f"{f} cannot be empty", f)
    if "stage" in sent and lead.converted_client_id and body.stage != "won":
        raise problem(409, "lead_converted", "This lead became a client; its stage stays “won”.", "stage")
    before = snapshot(lead)
    extra: dict[str, Any] = {}
    values: dict[str, Any] = {f: getattr(body, f) for f in sent if f != "phone_country"}
    if "phone" in sent:
        values["phone"] = clean_phone(body.phone, body.phone_country)
    if "website" in sent:
        values["website"] = clean_website(body.website)
    if "email" in sent:
        values["email"] = body.email.lower() if body.email else None
    if "owner_user_id" in sent and body.owner_user_id != lead.owner_user_id:
        check_owner(db, body.owner_user_id)
    if "found_url" in sent:
        values["found_url"] = clean_found_url(body.found_url)
    if "assigned_agent_id" in sent and body.assigned_agent_id != lead.assigned_agent_id:
        check_agent(db, body.assigned_agent_id)
    if values.get("next_follow_up_at") and (values.get("stage") or lead.stage) in CLOSED:
        raise problem(422, "closed_no_follow_up", "Won or lost leads have no follow-up", "next_follow_up_at")
    for f, v in values.items():
        setattr(lead, f, v)
    if sent & {"website", "email", "phone"}:
        lead.domain = domain_of(lead.website)
        refuse_duplicate(db, lead)
    apply_stage_rules(lead, extra)
    db.flush()
    db.refresh(lead)
    after = snapshot(lead)
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
    if changes:
        keys = set(changes)
        if "stage" in keys and keys <= {"stage", "lost_reason", "next_follow_up_at", "next_follow_up_note"}:
            action = "lead.stage_changed"
        elif keys <= {"next_follow_up_at", "next_follow_up_note"}:
            action = "lead.follow_up_set"
        else:
            action = "lead.updated"
        audit.record(db, action, request=request, user=auth.user, entity_type="lead", entity_id=lead.id, details={"name": lead.name, "changes": changes, **extra})
    db.commit()
    db.refresh(lead)
    return detail(db, lead)


@router.delete("/{lead_id}", status_code=204, summary="Delete a lead and its activities (optionally never contact it again)")
def delete_lead(lead_id: str, request: Request, do_not_contact: bool = False, reason: str | None = Query(None, max_length=300),
                auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    lead = get_or_404(db, lead_id)
    added = []
    if do_not_contact:  # e.g. the person asked to be removed: keep their email/phone/domain so they are not rediscovered
        have = {(d.kind, d.value) for d in dnc_matches(db, email=lead.email, phone=lead.phone, domain=lead.domain)}
        for kind, value in dnc_values(lead.email, lead.phone, lead.domain):
            if (kind, value) not in have:
                db.add(DoNotContact(kind=kind, value=value, reason=(reason or "").strip() or None, created_by_user_id=auth.user.id))
                added.append(f"{kind}:{value}")
    audit.record(db, "lead.deleted", request=request, user=auth.user, entity_type="lead", entity_id=lead.id,
                 details={**snapshot(lead), "do_not_contact_added": added})
    db.flush()
    db.delete(lead)
    db.commit()
    return Response(status_code=204)


# ---------- activities ----------

@router.get("/{lead_id}/activities", response_model=list[ActivityItem], summary="Activity log of a lead (newest first)")
def list_activities(lead_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> list[dict]:
    lead = get_or_404(db, lead_id)
    rows = list(db.scalars(
        select(LeadActivity).where(LeadActivity.lead_id == lead.id).order_by(LeadActivity.occurred_at.desc(), LeadActivity.created_at.desc()).limit(200)
    ))
    users = users_by_id(db, {r.created_by_user_id for r in rows})
    return [
        dict(id=str(r.id), kind=r.kind, body=r.body, occurred_at=r.occurred_at, created_at=r.created_at,
             created_by=user_ref(users.get(r.created_by_user_id)) if r.created_by_user_id else None)
        for r in rows
    ]


@router.post("/{lead_id}/activities", response_model=ActivityItem, status_code=201, summary="Record a call, message, meeting or note")
def add_activity(lead_id: str, body: ActivityCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    lead = get_or_404(db, lead_id)
    now = datetime.now(timezone.utc)
    when = body.occurred_at or now
    if when > now + timedelta(minutes=5):
        raise problem(422, "activity_in_future", "An activity records something that already happened; use the follow-up for the future", "occurred_at")
    a = LeadActivity(lead_id=lead.id, kind=body.kind, body=body.body, occurred_at=when, created_by_user_id=auth.user.id)
    db.add(a)
    db.flush()
    db.refresh(a)
    audit.record(db, "lead.activity_added", request=request, user=auth.user, entity_type="lead", entity_id=lead.id,
                 details={"name": lead.name, "kind": a.kind, "occurred_at": a.occurred_at.isoformat()})
    db.commit()
    return dict(id=str(a.id), kind=a.kind, body=a.body, occurred_at=a.occurred_at, created_at=a.created_at, created_by=user_ref(auth.user))


@router.delete("/{lead_id}/activities/{activity_id}", status_code=204, summary="Remove an activity recorded by mistake")
def delete_activity(lead_id: str, activity_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    lead = get_or_404(db, lead_id)
    try:
        a = db.get(LeadActivity, uuid.UUID(activity_id))
    except ValueError:
        a = None
    if a is None or a.lead_id != lead.id:
        raise problem(404, "activity_not_found", "Activity not found")
    body = a.body if len(a.body) <= NOTES_PREVIEW else a.body[:NOTES_PREVIEW] + "…"
    audit.record(db, "lead.activity_deleted", request=request, user=auth.user, entity_type="lead", entity_id=lead.id,
                 details={"name": lead.name, "kind": a.kind, "body": body})
    db.delete(a)
    db.commit()
    return Response(status_code=204)


# ---------- convert ----------

@router.post("/{lead_id}/convert", response_model=LeadDetail, summary="Mark won and create (or link) the client")
def convert_lead(lead_id: str, request: Request, body: ConvertBody | None = None, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    if not auth.can("clients.manage"):
        raise problem(403, "forbidden", "Converting a lead also needs permission to manage clients")
    lead = get_or_404(db, lead_id)
    if lead.converted_client_id:
        raise problem(409, "lead_already_converted", "This lead is already a client")
    before = snapshot(lead)
    now = datetime.now(timezone.utc)
    if body and body.client_id:
        client = db.get(Client, body.client_id)
        if client is None:
            raise problem(422, "invalid_client", "Client not found", "client_id")
        created = False
    else:
        # Same name or email as an existing client: tell the UI which one, so it can offer linking instead.
        for cond, code in ((func.lower(Client.name) == lead.name.lower(), "name_taken"),
                           (func.lower(Client.email) == (lead.email or "").lower(), "email_taken")):
            if code == "email_taken" and not lead.email:
                continue
            existing = db.scalar(select(Client).where(cond))
            if existing:
                exc = problem(409, code, "A client with the same " + ("name" if code == "name_taken" else "email") + " already exists")
                exc.detail["client"] = {"id": str(existing.id), "name": existing.name}
                raise exc
        label = "الخدمة المطلوبة" if auth.user.preferred_language == "ar" else "Service"  # in the converting user's language
        notes = "\n\n".join(x for x in (f"{label}: {lead.service}" if lead.service else None, lead.notes) if x) or None
        owner = db.get(User, lead.owner_user_id) if lead.owner_user_id else None  # an inactive owner is not carried over
        client = Client(
            name=lead.name, contact_name=lead.contact_name, email=lead.email, phone=lead.phone, website=lead.website,
            country=lead.country, city=lead.city, source=lead.source, status="active", notes=notes[:5000] if notes else None,
            owner_user_id=owner.id if owner and owner.is_active else None,
            created_by_user_id=auth.user.id,
        )
        check_unique(db, client.name, client.email)
        db.add(client)
        db.flush()
        db.refresh(client)
        audit.record(db, "client.created", request=request, user=auth.user, entity_type="client", entity_id=client.id,
                     details={**client_snapshot(client), "from_lead": str(lead.id)})
        created = True
    lead.stage = "won"
    lead.converted_client_id = client.id
    lead.converted_at = now
    apply_stage_rules(lead, {})
    db.flush()
    db.refresh(lead)
    after = snapshot(lead)
    audit.record(db, "lead.converted", request=request, user=auth.user, entity_type="lead", entity_id=lead.id,
                 details={"name": lead.name, "client_id": str(client.id), "client_name": client.name, "client_created": created,
                          "changes": {k: [before[k], after[k]] for k in after if before[k] != after[k]}})
    commit_or_conflict(db)
    db.refresh(lead)
    return detail(db, lead)
