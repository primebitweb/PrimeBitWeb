"""Services and packages catalog (Phase 10.1): list (search, filters), detail, create, update, delete.

Read: services.read · Change: services.manage. Every change is audited with old -> new values.
Prices are sent as the full list (one per currency) and replace the previous ones. Hiding a service
(active = false) keeps it for history; quotations (10.2) copy names and prices when they are written.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import AuthContext, get_db, require_permission
from app.models import Service, ServicePrice

router = APIRouter(prefix="/services", tags=["services"])

READ = require_permission("services.read")
MANAGE = require_permission("services.manage")

Category = Literal["website", "online_store", "landing_page", "redesign", "maintenance", "seo", "hosting", "custom_development", "other"]
Pricing = Literal["fixed", "starting_from", "hourly", "monthly", "yearly"]
Currency = Literal["EGP", "USD", "EUR", "SAR", "AED", "KWD", "QAR", "GBP"]
MAX_INCLUDES = 20


def problem(status: int, code: str, message: str, field: str | None = None) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    if field:
        detail["field"] = field
    return HTTPException(status_code=status, detail=detail)


# ---------- schemas ----------

class Price(BaseModel):
    currency: Currency
    amount: Decimal = Field(gt=0, le=Decimal("999999999999.99"), max_digits=14, decimal_places=2)


class ServiceItem(BaseModel):
    id: str
    code: str
    name: str
    name_ar: str | None
    category: str
    pricing: str
    prices: list[Price]
    delivery_days: int | None
    active: bool
    sort_order: int
    updated_at: datetime


class ServiceDetail(ServiceItem):
    description: str | None
    description_ar: str | None
    includes: list[str]
    created_at: datetime


class ServicePage(BaseModel):
    items: list[ServiceItem]
    total: int
    limit: int
    offset: int


def _blank(v: Any) -> Any:
    if isinstance(v, str):
        v = v.strip() if "\n" in v else " ".join(v.split())
        return v or None
    return v


class _Fields(BaseModel):
    name_ar: str | None = Field(None, max_length=150)
    description: str | None = Field(None, max_length=4000)
    description_ar: str | None = Field(None, max_length=4000)
    includes: list[str] | None = Field(None, max_length=MAX_INCLUDES)
    delivery_days: int | None = Field(None, ge=1, le=365)
    sort_order: int | None = Field(None, ge=0, le=10000)
    prices: list[Price] | None = Field(None, max_length=8)

    _clean = field_validator("name_ar", "description", "description_ar", mode="before")(lambda cls, v: _blank(v))

    @field_validator("includes", mode="before")
    @classmethod
    def _inc(cls, v: Any) -> Any:
        if isinstance(v, list):
            return [x for x in (" ".join(str(i).split())[:200] for i in v) if x]
        return v

    @field_validator("prices")
    @classmethod
    def _one_per_currency(cls, v: list[Price] | None) -> list[Price] | None:
        if v is not None and len({p.currency for p in v}) != len(v):
            raise ValueError("one price per currency")
        return v


class ServiceCreate(_Fields):
    name: str = Field(min_length=1, max_length=150)
    category: Category = "website"
    pricing: Pricing = "fixed"
    active: bool = True

    _name = field_validator("name", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)


class ServiceUpdate(_Fields):
    name: str | None = Field(None, min_length=1, max_length=150)
    category: Category | None = None
    pricing: Pricing | None = None
    active: bool | None = None

    _name = field_validator("name", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)


# ---------- helpers ----------

def _prices(s: Service) -> list[dict[str, Any]]:
    return [{"currency": p.currency, "amount": p.amount} for p in s.prices]


def item(s: Service) -> dict[str, Any]:
    return dict(id=str(s.id), code=s.code, name=s.name, name_ar=s.name_ar, category=s.category, pricing=s.pricing, prices=_prices(s),
                delivery_days=s.delivery_days, active=s.active, sort_order=s.sort_order, updated_at=s.updated_at)


def detail(s: Service) -> dict[str, Any]:
    return {**item(s), "description": s.description, "description_ar": s.description_ar, "includes": list(s.includes or []),
            "created_at": s.created_at}


def snapshot(s: Service) -> dict[str, Any]:
    return {
        "name": s.name, "name_ar": s.name_ar, "category": s.category, "pricing": s.pricing, "active": s.active,
        "delivery_days": s.delivery_days, "sort_order": s.sort_order, "includes": list(s.includes or []),
        "description": (s.description or "")[:200] or None, "description_ar": (s.description_ar or "")[:200] or None,
        "prices": {p.currency: str(p.amount) for p in s.prices},
    }


def get_or_404(db: Session, service_id: str) -> Service:
    try:
        sid = uuid.UUID(service_id)
    except ValueError:
        raise problem(404, "service_not_found", "Service not found") from None
    s = db.get(Service, sid)
    if s is None:
        raise problem(404, "service_not_found", "Service not found")
    return s


def check_name(db: Session, name: str, exclude: uuid.UUID | None = None) -> None:
    stmt = select(Service.id).where(func.lower(Service.name) == name.lower())
    if exclude:
        stmt = stmt.where(Service.id != exclude)
    if db.scalar(stmt.limit(1)) is not None:
        raise problem(409, "name_taken", "A service with this name already exists", "name")


def set_prices(s: Service, prices: list[Price]) -> None:
    by_currency = {p.currency: p for p in s.prices}
    wanted = {p.currency: p.amount for p in prices}
    for cur, row in by_currency.items():
        if cur not in wanted:
            s.prices.remove(row)
    for cur, amount in wanted.items():
        if cur in by_currency:
            by_currency[cur].amount = amount
        else:
            s.prices.append(ServicePrice(currency=cur, amount=amount))


def commit_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "conflict", "Another service with the same name was just saved") from None


# ---------- endpoints ----------

@router.get("", response_model=ServicePage, summary="List services and packages")
def list_services(
    q: str | None = Query(None, max_length=100),
    category: Category | None = None,
    active: bool | None = Query(None, description="true: shown in the catalog, false: hidden; leave out for all"),
    currency: Currency | None = Query(None, description="only services with a price in this currency"),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    conds = []
    if category:
        conds.append(Service.category == category)
    if active is not None:
        conds.append(Service.active.is_(active))
    if currency:
        conds.append(Service.id.in_(select(ServicePrice.service_id).where(ServicePrice.currency == currency)))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        conds.append(or_(func.lower(Service.name).like(like), func.lower(Service.name_ar).like(like),
                         func.lower(Service.description).like(like), func.lower(Service.description_ar).like(like)))
    total = db.scalar(select(func.count()).select_from(Service).where(*conds)) or 0
    rows = list(db.scalars(select(Service).where(*conds).order_by(Service.active.desc(), Service.sort_order, func.lower(Service.name))
                           .limit(limit).offset(offset)))
    return {"items": [item(s) for s in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{service_id}", response_model=ServiceDetail, summary="Service details")
def get_service(service_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return detail(get_or_404(db, service_id))


@router.post("", response_model=ServiceDetail, status_code=201, summary="Add a service or package")
def create_service(body: ServiceCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    check_name(db, body.name)
    s = Service(name=body.name, name_ar=body.name_ar, category=body.category, pricing=body.pricing, description=body.description,
                description_ar=body.description_ar, includes=body.includes or [], delivery_days=body.delivery_days, active=body.active,
                sort_order=body.sort_order or 0, created_by_user_id=auth.user.id)
    set_prices(s, body.prices or [])
    db.add(s)
    db.flush()
    db.refresh(s)
    audit.record(db, "service.created", request=request, user=auth.user, entity_type="service", entity_id=s.id,
                 details={"code": s.code, **snapshot(s)})
    commit_or_conflict(db)
    db.refresh(s)
    return detail(s)


@router.patch("/{service_id}", response_model=ServiceDetail, summary="Update a service: details, prices, show or hide")
def update_service(service_id: str, body: ServiceUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    s = get_or_404(db, service_id)
    sent = body.model_fields_set
    for f in ("name", "category", "pricing", "active", "includes", "prices", "sort_order"):
        if f in sent and getattr(body, f) is None:
            raise problem(422, "required", f"{f} cannot be empty", f)
    if "name" in sent and body.name.lower() != s.name.lower():
        check_name(db, body.name, exclude=s.id)
    before = snapshot(s)
    for f in sent - {"prices"}:
        setattr(s, f, getattr(body, f))
    if "prices" in sent:
        set_prices(s, body.prices)
    db.flush()
    db.refresh(s)
    after = snapshot(s)
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
    if changes:
        action = ("service.shown" if s.active else "service.hidden") if list(changes) == ["active"] else "service.updated"
        audit.record(db, action, request=request, user=auth.user, entity_type="service", entity_id=s.id,
                     details={"code": s.code, "name": s.name, "changes": changes})
    commit_or_conflict(db)
    db.refresh(s)
    return detail(s)


@router.delete("/{service_id}", status_code=204, summary="Delete a service (hide it instead to keep it for history)")
def delete_service(service_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    s = get_or_404(db, service_id)
    audit.record(db, "service.deleted", request=request, user=auth.user, entity_type="service", entity_id=s.id,
                 details={"code": s.code, **snapshot(s)})
    db.flush()
    db.delete(s)
    db.commit()
    return Response(status_code=204)
