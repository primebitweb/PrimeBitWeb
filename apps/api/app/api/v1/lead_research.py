"""Lead Generation Center foundation (Phase 11b.1): findings, transparent score, merging duplicates, do-not-contact.

  GET    /leads/{id}/findings              facts and opinions about the lead, each with its basis and source
  POST   /leads/{id}/findings              add one (verified needs a source address)
  DELETE /leads/{id}/findings/{fid}        remove a wrong one (a correction = remove + add)
  PUT    /leads/{id}/score                 set the score from its reasons (the score is their sum), or clear it
  POST   /leads/{id}/merge                 move another lead (same company) into this one
  POST   /leads/{id}/analyze               read the lead's website and save measured facts + a suggested score (11b.2)
  POST   /leads/{id}/findings/from-research save Omar's latest research opinions as "AI assessment" findings (11b.2)
  GET    /do-not-contact                   the list
  POST   /do-not-contact                   add an email, phone or domain
  DELETE /do-not-contact/{id}              remove

Read: leads.read · Change: leads.manage. Nothing here contacts anyone.
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AwareDatetime, BaseModel, Field, field_validator
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.clients import clean_website, problem, user_ref
from app.api.v1.leads import MANAGE, READ, get_or_404, snapshot, users_by_id
from app.core import audit
from app.core.deps import AuthContext, get_db
from app.core.leadkeys import domain_of, email_key
from app.core.phone import InvalidPhone, normalize_phone
from app.core.lead_analysis import analyze
from app.models import Agent, AgentTask, DoNotContact, Lead, LeadActivity, LeadFinding

router = APIRouter(tags=["lead generation"])

Area = Literal["design", "wordpress", "speed", "mobile", "technical", "ecommerce", "conversion", "maintenance", "business", "contact", "other"]
Basis = Literal["verified", "ai_assessment", "estimate", "missing"]
MAX_FINDINGS = 200
MAX_REASONS = 12


# ---------- findings ----------

class FindingIn(BaseModel):
    area: Area
    basis: Basis
    statement: str = Field(min_length=1, max_length=2000)
    source_url: str | None = Field(None, max_length=500)
    collected_at: AwareDatetime | None = None

    _strip = field_validator("statement", "source_url", mode="before")(lambda cls, v: (v.strip() or None) if isinstance(v, str) else v)


def finding_out(f: LeadFinding, users: dict, agents: dict) -> dict[str, Any]:
    agent = agents.get(f.agent_id)
    return {"id": str(f.id), "area": f.area, "basis": f.basis, "statement": f.statement, "source_url": f.source_url,
            "collected_at": f.collected_at, "created_at": f.created_at, "check_key": f.check_key,
            "created_by": user_ref(users[f.created_by_user_id]).model_dump() if f.created_by_user_id in users else None,
            "agent": {"id": str(agent.id), "name": agent.name, "name_ar": agent.name_ar} if agent else None}


@router.get("/leads/{lead_id}/findings", summary="What is known about a lead, and how")
def list_findings(lead_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> list[dict]:
    lead = get_or_404(db, lead_id)
    rows = list(db.scalars(select(LeadFinding).where(LeadFinding.lead_id == lead.id)
                           .order_by(LeadFinding.area, LeadFinding.collected_at.desc()).limit(MAX_FINDINGS)))
    users = users_by_id(db, {r.created_by_user_id for r in rows})
    ids = {r.agent_id for r in rows if r.agent_id}
    agents = {a.id: a for a in db.scalars(select(Agent).where(Agent.id.in_(ids)))} if ids else {}
    return [finding_out(r, users, agents) for r in rows]


@router.post("/leads/{lead_id}/findings", status_code=201, summary="Record a finding with its basis and source")
def add_finding(lead_id: str, body: FindingIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    lead = get_or_404(db, lead_id)
    if not body.statement:
        raise problem(422, "required", "Write the finding", "statement")
    source = clean_website(body.source_url)[:500] if body.source_url else None
    if body.basis == "verified" and not source:
        raise problem(422, "source_required", "A verified finding needs the address where it can be checked", "source_url")
    count = db.scalar(select(func.count()).select_from(LeadFinding).where(LeadFinding.lead_id == lead.id)) or 0
    if count >= MAX_FINDINGS:
        raise problem(422, "too_many", f"At most {MAX_FINDINGS} findings per lead")
    now = datetime.now(timezone.utc)
    f = LeadFinding(lead_id=lead.id, area=body.area, basis=body.basis, statement=body.statement, source_url=source,
                    collected_at=min(body.collected_at or now, now), created_by_user_id=auth.user.id)
    db.add(f)
    db.flush()
    db.refresh(f)
    audit.record(db, "lead.finding_added", request=request, user=auth.user, entity_type="lead", entity_id=lead.id,
                 details={"name": lead.name, "area": f.area, "basis": f.basis, "statement": f.statement[:300], "source_url": source})
    db.commit()
    return finding_out(f, {auth.user.id: auth.user}, {})


@router.delete("/leads/{lead_id}/findings/{finding_id}", status_code=204, summary="Remove a wrong finding")
def delete_finding(lead_id: str, finding_id: uuid.UUID, request: Request, auth: AuthContext = Depends(MANAGE),
                   db: Session = Depends(get_db)) -> Response:
    lead = get_or_404(db, lead_id)
    f = db.get(LeadFinding, finding_id)
    if f is None or f.lead_id != lead.id:
        raise problem(404, "finding_not_found", "Finding not found")
    audit.record(db, "lead.finding_deleted", request=request, user=auth.user, entity_type="lead", entity_id=lead.id,
                 details={"name": lead.name, "area": f.area, "basis": f.basis, "statement": f.statement[:300]})
    db.delete(f)
    db.commit()
    return Response(status_code=204)


# ---------- score ----------

class Reason(BaseModel):
    factor: str = Field(min_length=1, max_length=120)
    points: int = Field(ge=-100, le=100)
    basis: Basis
    note: str | None = Field(None, max_length=300)

    _strip = field_validator("factor", "note", mode="before")(lambda cls, v: (v.strip() or None) if isinstance(v, str) else v)


class ScoreIn(BaseModel):
    reasons: list[Reason] = Field(default_factory=list, max_length=MAX_REASONS)
    priority: Literal["low", "normal", "high"] | None = None


@router.put("/leads/{lead_id}/score", summary="Score a lead from its reasons (empty reasons clear the score)")
def set_score(lead_id: str, body: ScoreIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    lead = get_or_404(db, lead_id)
    if any(not r.factor for r in body.reasons):
        raise problem(422, "required", "Every reason needs a name", "reasons")
    total = sum(r.points for r in body.reasons)
    if body.reasons and not 0 <= total <= 100:
        raise problem(422, "score_out_of_range", f"The reasons add up to {total}; a score is between 0 and 100", "reasons")
    before = {"score": lead.score, "priority": lead.priority}
    lead.score_reasons = [r.model_dump() for r in body.reasons]
    lead.score = total if body.reasons else None
    lead.scored_at = datetime.now(timezone.utc) if body.reasons else None
    lead.scored_by = auth.user.full_name if body.reasons else None
    if body.priority:
        lead.priority = body.priority
    audit.record(db, "lead.scored", request=request, user=auth.user, entity_type="lead", entity_id=lead.id,
                 details={"name": lead.name, "before": before, "score": lead.score, "priority": lead.priority,
                          "reasons": lead.score_reasons})
    db.commit()
    return {"score": lead.score, "priority": lead.priority, "score_reasons": lead.score_reasons, "scored_at": lead.scored_at,
            "scored_by": lead.scored_by}


# ---------- merge ----------

class MergeIn(BaseModel):
    other_id: uuid.UUID


MERGE_FIELDS = ("contact_name", "email", "phone", "website", "domain", "country", "city", "service", "industry", "estimated_value",
                "notes", "found_url", "found_at", "assigned_agent_id", "next_action", "owner_user_id")


@router.post("/leads/{lead_id}/merge", summary="Merge another lead of the same company into this one")
def merge(lead_id: str, body: MergeIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    lead = get_or_404(db, lead_id)
    other = get_or_404(db, str(body.other_id))
    if other.id == lead.id:
        raise problem(422, "same_lead", "Choose another lead to merge")
    if other.converted_client_id:
        raise problem(409, "lead_converted", "The other lead is already a client; merge it the other way round")
    filled = []
    for f in MERGE_FIELDS:  # this lead keeps its own values; only empty ones are filled
        if getattr(lead, f) in (None, "") and getattr(other, f) not in (None, ""):
            setattr(lead, f, getattr(other, f))
            filled.append(f)
    if other.notes and lead.notes and other.notes not in lead.notes:
        lead.notes = f"{lead.notes}\n\n{other.notes}"[:5000]
    if lead.score is None and other.score is not None:
        lead.score, lead.score_reasons, lead.scored_at, lead.scored_by = other.score, other.score_reasons, other.scored_at, other.scored_by
    if other.priority == "high":
        lead.priority = "high"
    moved_a = db.execute(update(LeadActivity).where(LeadActivity.lead_id == other.id).values(lead_id=lead.id)).rowcount
    moved_f = db.execute(update(LeadFinding).where(LeadFinding.lead_id == other.id).values(lead_id=lead.id)).rowcount
    db.add(LeadActivity(lead_id=lead.id, kind="note", created_by_user_id=auth.user.id,
                        body=f"Merged with “{other.name}” (stage {other.stage}, added {other.created_at:%Y-%m-%d})."))
    audit.record(db, "lead.merged", request=request, user=auth.user, entity_type="lead", entity_id=lead.id,
                 details={"name": lead.name, "merged": snapshot(other), "merged_id": str(other.id), "filled": filled,
                          "activities_moved": moved_a, "findings_moved": moved_f})
    db.flush()
    db.delete(other)
    db.commit()
    from app.api.v1.leads import detail

    db.refresh(lead)
    return detail(db, lead)


# ---------- website analysis (11b.2) ----------

ANALYZE_EVERY = timedelta(minutes=10)   # not more often per lead: we read someone else's website


def save_analysis(db: Session, lead: Lead, result: dict, *, user, request=None, now: datetime) -> None:
    """Keep a website analysis on the lead (also used by lead campaigns, Phase 13.1). Running it again replaces what
    the last analysis found; findings written by people are kept. The caller commits."""
    db.execute(delete(LeadFinding).where(LeadFinding.lead_id == lead.id, LeadFinding.check_key.like("site.%")))
    for f in result["findings"]:
        db.add(LeadFinding(lead_id=lead.id, area=f["area"], basis=f["basis"], statement=f["statement"][:2000],
                           source_url=f["source_url"][:500], collected_at=now, created_by_user_id=user.id if user else None,
                           check_key=f["check_key"]))
    lead.analysis = {"summary": result["summary"], "suggested": result["suggested"], "website": lead.website}
    lead.analyzed_at = now
    audit.record(db, "lead.analyzed", request=request, user=user, entity_type="lead", entity_id=lead.id,
                 details={"name": lead.name, "website": lead.website, "reachable": result["summary"]["reachable"],
                          "findings": len(result["findings"]), "suggested_score": result["suggested"]["score"]})


@router.post("/leads/{lead_id}/analyze", summary="Read the lead's website: measured facts + a suggested score (no AI)")
def analyze_website(lead_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    from app.api.v1.leads import detail

    lead = get_or_404(db, lead_id)
    if not lead.website:
        raise problem(422, "no_website", "Add the lead's website first", "website")
    if lead.domain and db.scalar(select(DoNotContact).where(DoNotContact.kind == "domain", DoNotContact.value == lead.domain)):
        raise problem(409, "do_not_contact", "This website is on the do-not-contact list")
    now = datetime.now(timezone.utc)
    # The 10-minute wait protects a site we could read. It does not apply when the last try did not open the site
    # (it may be back now) or when the website address was changed since.
    last = lead.analysis or {}
    worked = bool((last.get("summary") or {}).get("reachable")) and last.get("website") == lead.website
    if worked and lead.analyzed_at and now - lead.analyzed_at < ANALYZE_EVERY:
        exc = problem(409, "too_soon", "This website was analysed a few minutes ago; try again later")
        exc.detail["retry_after_seconds"] = int((ANALYZE_EVERY - (now - lead.analyzed_at)).total_seconds()) + 1
        raise exc
    settings = request.app.state.settings
    result = analyze(lead.website, lang=auth.user.preferred_language, allow_private=settings.research_allow_private_hosts, now=now)
    save_analysis(db, lead, result, user=auth.user, request=request, now=now)
    db.commit()
    db.refresh(lead)
    return detail(db, lead)


@router.post("/leads/{lead_id}/findings/from-research", summary="Save Omar's latest research opinions as AI-assessment findings")
def findings_from_research(lead_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    lead = get_or_404(db, lead_id)
    task = db.scalar(select(AgentTask).where(AgentTask.lead_id == lead.id, AgentTask.kind == "lead_research", AgentTask.status == "succeeded",
                                            AgentTask.report.is_not(None)).order_by(AgentTask.started_at.desc()).limit(1))
    if task is None:
        raise problem(404, "no_research", "Omar has no finished research on this lead yet")
    report = task.report or {}
    items: list[tuple[str, str, str, str | None]] = []   # key, area, statement, source
    if report.get("summary"):
        items.append((f"omar.{task.code}.summary", "business", str(report["summary"])[:2000], None))
    for i, o in enumerate((report.get("opportunities") or [])[:10], start=1):
        if not isinstance(o, dict) or not o.get("service"):
            continue
        text = f"{o['service']}: {o['why']}" if o.get("why") else str(o["service"])
        src = o.get("source") if isinstance(o.get("source"), str) and o["source"].startswith(("http://", "https://")) else None
        items.append((f"omar.{task.code}.{i}", "other", text[:2000], src[:500] if src else None))
    have = set(db.scalars(select(LeadFinding.check_key).where(LeadFinding.lead_id == lead.id, LeadFinding.check_key.like(f"omar.{task.code}.%"))))
    added = 0
    for key, area, text, src in items:
        if key in have:
            continue
        db.add(LeadFinding(lead_id=lead.id, area=area, basis="ai_assessment", statement=text, source_url=src,
                           collected_at=task.finished_at or task.started_at, agent_id=task.agent_id, check_key=key))
        added += 1
    if added:
        audit.record(db, "lead.findings_from_research", request=request, user=auth.user, entity_type="lead", entity_id=lead.id,
                     details={"name": lead.name, "task": task.code, "added": added})
    db.commit()
    return {"task": task.code, "added": added, "already": len(items) - added}


# ---------- do not contact ----------

class DncIn(BaseModel):
    kind: Literal["email", "phone", "domain"]
    value: str = Field(min_length=1, max_length=255)
    reason: str | None = Field(None, max_length=300)


def normalise(kind: str, value: str) -> str:
    v = value.strip()
    if kind == "email":
        if "@" not in v or " " in v:
            raise problem(422, "invalid_value", "Write a whole email address", "value")
        return email_key(v)
    if kind == "phone":
        try:
            return normalize_phone(v, None if v.startswith(("+", "00")) else "EG")
        except InvalidPhone as e:
            raise problem(422, "invalid_phone", str(e), "value") from None
    d = domain_of(v)
    if not d or "." not in d.split("/")[0]:
        raise problem(422, "invalid_value", "Write a website or domain like example.com", "value")
    return d


def dnc_out(d: DoNotContact, users: dict) -> dict[str, Any]:
    return {"id": str(d.id), "kind": d.kind, "value": d.value, "reason": d.reason, "created_at": d.created_at,
            "created_by": user_ref(users[d.created_by_user_id]).model_dump() if d.created_by_user_id in users else None}


@router.get("/do-not-contact", summary="Emails, phones and domains never to contact")
def list_dnc(q: str | None = Query(None, max_length=100), _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> list[dict]:
    query = select(DoNotContact).order_by(DoNotContact.created_at.desc()).limit(500)
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(DoNotContact.value.like(like), func.lower(DoNotContact.reason).like(like)))
    rows = list(db.scalars(query))
    users = users_by_id(db, {r.created_by_user_id for r in rows})
    return [dnc_out(r, users) for r in rows]


@router.post("/do-not-contact", status_code=201, summary="Add to the do-not-contact list")
def add_dnc(body: DncIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    value = normalise(body.kind, body.value)
    if db.scalar(select(DoNotContact).where(DoNotContact.kind == body.kind, DoNotContact.value == value)):
        raise problem(409, "already_listed", "Already on the list", "value")
    d = DoNotContact(kind=body.kind, value=value, reason=(body.reason or "").strip() or None, created_by_user_id=auth.user.id)
    db.add(d)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise problem(409, "already_listed", "Already on the list", "value") from None
    db.refresh(d)
    audit.record(db, "do_not_contact.added", request=request, user=auth.user, entity_type="do_not_contact", entity_id=d.id,
                 details={"kind": d.kind, "value": d.value, "reason": d.reason})
    db.commit()
    return dnc_out(d, {auth.user.id: auth.user})


@router.delete("/do-not-contact/{dnc_id}", status_code=204, summary="Remove from the do-not-contact list")
def delete_dnc(dnc_id: uuid.UUID, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    d = db.get(DoNotContact, dnc_id)
    if d is None:
        raise problem(404, "not_found", "Not on the list")
    audit.record(db, "do_not_contact.removed", request=request, user=auth.user, entity_type="do_not_contact", entity_id=d.id,
                 details={"kind": d.kind, "value": d.value, "reason": d.reason})
    db.delete(d)
    db.commit()
    return Response(status_code=204)

