"""Lead campaigns (Phase 13.1): finding new leads in public data (Overture Maps places).

  GET    /lead-campaigns/options          cities, goals, industries, partner types, today's limit
  GET    /lead-campaigns                  the campaigns
  POST   /lead-campaigns                  create one                                              leads.manage
  GET    /lead-campaigns/{id}             one campaign: what the last scan / preview / import found, its leads
  PATCH  /lead-campaigns/{id}             change filters, limits, active                          leads.manage
  DELETE /lead-campaigns/{id}             delete it (the leads it found stay)                     leads.manage
  POST   /lead-campaigns/{id}/scan        count places per industry (background)                  leads.manage
  POST   /lead-campaigns/{id}/preview     the places an import would add now (background)         leads.manage
  POST   /lead-campaigns/{id}/import      add them as new leads (background)                      leads.manage

Reading public data and adding leads only: nothing contacts anyone.
"""

import uuid
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.clients import problem, user_ref
from app.core import audit
from app.core import lead_finder as lf
from app.core.approvals import get_controls
from app.core.deps import AuthContext, get_db, require_permission
from app.models import Lead, LeadCampaign, User

router = APIRouter(prefix="/lead-campaigns", tags=["leads: campaigns"])
READ = require_permission("leads.read")
MANAGE = require_permission("leads.manage")
Goal = Literal["no_website", "improve_website", "partners"]


def _engine(request: Request):
    from app.core.database import get_engine

    return get_engine(request.app.state.settings.database_url)


def get_or_404(db: Session, cid: uuid.UUID) -> LeadCampaign:
    c = db.get(LeadCampaign, cid)
    if c is None:
        raise problem(404, "campaign_not_found", "Campaign not found")
    return c


def _groups(goal: str) -> dict:
    return lf.GOALS[goal]


def out(db: Session, c: LeadCampaign, request: Request, full: bool = False) -> dict[str, Any]:
    s = request.app.state.settings
    city = lf.CITIES.get(c.city)
    d: dict[str, Any] = {
        "id": str(c.id), "code": c.code, "name": c.name, "goal": c.goal, "country": c.country, "city": c.city,
        "city_name": city["name"] if city else c.city, "city_name_ar": city["name_ar"] if city else c.city,
        "area": [float(c.min_lon), float(c.min_lat), float(c.max_lon), float(c.max_lat)],
        "industries": list(c.industries or []), "require_contact": c.require_contact, "analyze_websites": c.analyze_websites,
        "min_confidence": float(c.min_confidence), "per_run_limit": c.per_run_limit, "total_limit": c.total_limit,
        "is_active": c.is_active, "imported_count": c.imported_count,
        "job": c.job if not (c.job in ("scanning", "previewing", "importing") and lf.busy(db) is None) else "idle",
        "job_error": c.job_error, "release": c.release, "scanned_at": c.scanned_at, "previewed_at": c.previewed_at,
        "last_import_at": c.last_import_at, "created_at": c.created_at, "updated_at": c.updated_at,
    }
    if full:
        creator = db.get(User, c.created_by_user_id) if c.created_by_user_id else None
        leads = list(db.scalars(select(Lead).where(Lead.campaign_id == c.id).order_by(Lead.score.desc().nulls_last(), Lead.created_at)
                                .limit(100)))
        d.update(scan=c.scan, preview=c.preview, last_import=c.last_import, room=lf.room(db, s, c),
                 created_by=user_ref(creator).model_dump() if creator else None,
                 leads=[{"id": str(x.id), "name": x.name, "score": x.score, "priority": x.priority, "stage": x.stage,
                         "website": x.website, "phone": x.phone, "email": x.email, "industry": x.industry, "analyzed": x.analyzed_at is not None}
                        for x in leads])
    return d


@router.get("/options", summary="Cities, goals, industries and partner types for a campaign")
def options(request: Request, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict[str, Any]:
    s = request.app.state.settings
    return {
        "cities": [{"key": k, "country": v["country"], "name": v["name"], "name_ar": v["name_ar"], "area": list(v["box"])}
                   for k, v in lf.CITIES.items()],
        "goals": list(lf.GOALS),
        "industries": [{"key": k, "name": v["name"], "name_ar": v["name_ar"]} for k, v in lf.INDUSTRIES.items()],
        "partners": [{"key": k, "name": v["name"], "name_ar": v["name_ar"]} for k, v in lf.PARTNERS.items()],
        "daily_limit": s.leads_daily_import_limit, "imported_today": lf.imported_today(db, s),
        "source": {"name": lf.LICENSE, "release": s.overture_release or None, "local": bool(s.overture_places_path)},
    }


@router.get("", summary="Lead campaigns")
def list_campaigns(request: Request, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return [out(db, c, request) for c in db.scalars(select(LeadCampaign).order_by(LeadCampaign.created_at.desc()).limit(200))]


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    goal: Goal = "no_website"
    city: str = Field(min_length=1, max_length=60)
    country: Literal["EG", "SA"] | None = None                  # only for a custom area
    area: list[float] | None = Field(None, min_length=4, max_length=4)   # west, south, east, north (custom area)
    industries: list[str] = Field(default_factory=list, max_length=12)
    require_contact: bool = True
    analyze_websites: bool = True
    min_confidence: float = Field(0.6, ge=0, le=1)
    per_run_limit: int = Field(50, ge=1, le=200)
    total_limit: int = Field(300, ge=1, le=2000)

    _n = field_validator("name", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)

    @model_validator(mode="after")
    def _check(self) -> "CampaignIn":
        groups = _groups(self.goal)
        bad = [k for k in self.industries if k not in groups]
        if bad:
            raise ValueError(f"Unknown industries for this goal: {', '.join(bad)}")
        if self.city == "custom":
            if not self.area or not self.country:
                raise ValueError("A custom area needs its country and its box (west, south, east, north)")
            w, s, e, n = self.area
            if not (-180 <= w < e <= 180 and -90 <= s < n <= 90) or (e - w) > 1.5 or (n - s) > 1.5:
                raise ValueError("The area must be a box of at most 1.5 degrees each way")
        elif self.city not in lf.CITIES:
            raise ValueError("Choose one of the cities, or a custom area")
        return self


def _area(body: CampaignIn) -> tuple[str, tuple[float, float, float, float]]:
    if body.city == "custom":
        return body.country, tuple(body.area)   # type: ignore[return-value]
    c = lf.CITIES[body.city]
    return c["country"], c["box"]


@router.post("", status_code=201, summary="Create a lead campaign")
def create(body: CampaignIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict[str, Any]:
    country, (w, s, e, n) = _area(body)
    c = LeadCampaign(name=body.name, goal=body.goal, country=country, city=body.city, min_lon=Decimal(str(w)), min_lat=Decimal(str(s)),
                     max_lon=Decimal(str(e)), max_lat=Decimal(str(n)), industries=list(dict.fromkeys(body.industries)),
                     require_contact=body.require_contact, analyze_websites=body.analyze_websites,
                     min_confidence=Decimal(str(round(body.min_confidence, 2))), per_run_limit=body.per_run_limit,
                     total_limit=body.total_limit, created_by_user_id=auth.user.id)
    db.add(c)
    db.flush()
    audit.record(db, "lead_campaign.created", request=request, user=auth.user, entity_type="lead_campaign", entity_id=c.id,
                 details={"code": c.code, "name": c.name, "goal": c.goal, "city": c.city, "industries": c.industries})
    db.commit()
    return out(db, c, request, full=True)


@router.get("/{cid}", summary="One lead campaign")
def get_one(cid: uuid.UUID, request: Request, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict[str, Any]:
    return out(db, get_or_404(db, cid), request, full=True)


class CampaignPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    industries: list[str] | None = Field(None, max_length=12)
    require_contact: bool | None = None
    analyze_websites: bool | None = None
    min_confidence: float | None = Field(None, ge=0, le=1)
    per_run_limit: int | None = Field(None, ge=1, le=200)
    total_limit: int | None = Field(None, ge=1, le=2000)
    is_active: bool | None = None


@router.patch("/{cid}", summary="Change a campaign's filters, limits or whether it is active")
def patch(cid: uuid.UUID, body: CampaignPatch, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict[str, Any]:
    c = get_or_404(db, cid)
    if body.industries is not None and any(k not in _groups(c.goal) for k in body.industries):
        raise problem(422, "unknown_industry", "Choose industries of this campaign's goal", "industries")
    changes: dict[str, list] = {}
    for f in body.model_fields_set:
        v = getattr(body, f)
        if v is None:
            continue
        if f == "min_confidence":
            v = Decimal(str(round(v, 2)))
        if f == "industries":
            v = list(dict.fromkeys(v))
        if getattr(c, f) != v:
            changes[f] = [str(getattr(c, f)), str(v)]
            setattr(c, f, v)
    if changes:
        c.preview = None   # what an import would add depends on the filters
        audit.record(db, "lead_campaign.updated", request=request, user=auth.user, entity_type="lead_campaign", entity_id=c.id,
                     details={"code": c.code, "changes": changes})
    db.commit()
    return out(db, c, request, full=True)


@router.delete("/{cid}", status_code=204, summary="Delete a campaign (the leads it found stay)")
def delete(cid: uuid.UUID, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    c = get_or_404(db, cid)
    if lf.busy(db) is c:
        raise problem(409, "lead_job_busy", "Wait until this campaign's job ends")
    audit.record(db, "lead_campaign.deleted", request=request, user=auth.user, entity_type="lead_campaign", entity_id=c.id,
                 details={"code": c.code, "name": c.name, "imported": c.imported_count})
    db.delete(c)
    db.commit()
    return Response(status_code=204)


def _start(cid: uuid.UUID, kind: str, request: Request, auth: AuthContext, db: Session) -> dict[str, Any]:
    c = get_or_404(db, cid)
    if (b := lf.busy(db)) is not None:
        raise problem(409, "lead_job_busy", f"{b.code} is still working; try again when it ends")
    if kind == "import":
        if not c.is_active:
            raise problem(409, "campaign_paused", "This campaign is paused")
        if get_controls(db).emergency_stop:
            raise problem(409, "emergency_stop", "The emergency stop is on")
        if lf.room(db, request.app.state.settings, c)["run"] < 1:
            raise problem(409, "limit_reached", "This campaign or today's limit is reached")
    c.job = {"scan": "scanning", "preview": "previewing", "import": "importing"}[kind]
    c.job_error = None
    c.job_started_at = func.now()
    audit.record(db, f"lead_campaign.{kind}_started", request=request, user=auth.user, entity_type="lead_campaign", entity_id=c.id,
                 details={"code": c.code})
    db.commit()
    lf.start_job(_engine(request), request.app.state.settings, c.id, kind, auth.user.id)
    db.refresh(c)
    return out(db, c, request, full=True)


@router.post("/{cid}/scan", status_code=202, summary="Count the city's places per industry (in the background)")
def start_scan(cid: uuid.UUID, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict[str, Any]:
    return _start(cid, "scan", request, auth, db)


@router.post("/{cid}/preview", status_code=202, summary="The places an import would add now (in the background)")
def start_preview(cid: uuid.UUID, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict[str, Any]:
    return _start(cid, "preview", request, auth, db)


@router.post("/{cid}/import", status_code=202, summary="Add the places as new leads (in the background)")
def start_import(cid: uuid.UUID, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict[str, Any]:
    return _start(cid, "import", request, auth, db)
