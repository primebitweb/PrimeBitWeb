"""Quotations (Phase 10.2): price offers for a client or a lead, printed or saved as PDF and shared by a person.

Read: quotations.read · Change: quotations.manage. Totals are computed here from the lines, never taken from the
request. Only a draft can be changed or deleted; "sent" records that a person sent it (the platform never sends
anything), and a sent quotation stays as the client received it — make a copy to revise it.
Every change is audited.
"""

import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.deps import AuthContext, get_db, require_permission
from app.core.documents_email import history
from app.models import Agent, AgentTask, Client, Invoice, Lead, Quotation, QuotationItem, Service

router = APIRouter(prefix="/quotations", tags=["quotations"])

READ = require_permission("quotations.read")
MANAGE = require_permission("quotations.manage")

Currency = Literal["EGP", "USD", "EUR", "SAR", "AED", "KWD", "QAR", "GBP"]
Pricing = Literal["fixed", "starting_from", "hourly", "monthly", "yearly"]
Language = Literal["ar", "en"]
DiscountType = Literal["none", "percent", "amount"]
Status = Literal["draft", "sent", "accepted", "rejected", "cancelled"]
MAX_ITEMS = 50
DEFAULT_VALID_DAYS = 14
CENT = Decimal("0.01")
CODE_RE = re.compile(r"\bSRV-(\d{4,})\b")
ARABIC_RE = re.compile(r"[\u0600-\u06FF]")

# Which status can follow which. "draft" can't come back: copy the quotation to revise it.
NEXT: dict[str, tuple[str, ...]] = {"draft": ("sent", "cancelled"), "sent": ("accepted", "rejected", "cancelled")}

DEFAULT_TERMS = {
    "ar": "الدفع على 3 مراحل: 50% عند البدء، 30% عند اعتماد التصميم، 20% قبل الإطلاق.\n"
          "الأسعار لا تشمل الاستضافة والدومين (يدفعها العميل للمزوّد مباشرة باسمه)، ولا الإضافات المدفوعة ولا رسوم بوابات الدفع.\n"
          "أي طلب خارج نطاق هذا العرض يُسعّر بالساعة بتقدير مكتوب قبل البدء.",
    "en": "Payment in 3 stages: 50% to start, 30% at design approval, 20% before launch.\n"
          "Prices exclude hosting and domain (paid by the client directly to the provider, in the client's name), paid add-ons "
          "and payment-gateway fees.\nAnything outside the scope of this quotation is priced by the hour, with a written estimate first.",
}


def problem(status: int, code: str, message: str, field: str | None = None) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    if field:
        detail["field"] = field
    return HTTPException(status_code=status, detail=detail)


def money(v: Decimal) -> Decimal:
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


def today() -> date:
    return datetime.now(get_settings().company_tz).date()


# ---------- schemas ----------

def _blank(v: Any) -> Any:
    if isinstance(v, str):
        v = v.strip() if "\n" in v else " ".join(v.split())
        return v or None
    return v


class ItemIn(BaseModel):
    service_id: uuid.UUID | None = None
    name: str | None = Field(None, max_length=200)
    description: str | None = Field(None, max_length=2000)
    pricing: Pricing | None = None
    quantity: Decimal = Field(Decimal("1"), gt=0, le=Decimal("100000"), max_digits=10, decimal_places=2)
    unit_price: Decimal | None = Field(None, ge=0, le=Decimal("999999999999.99"), max_digits=14, decimal_places=2)

    _clean = field_validator("name", "description", mode="before")(lambda cls, v: _blank(v))


class _Fields(BaseModel):
    client_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    currency: Currency | None = None
    language: Language | None = None
    issue_date: date | None = None
    valid_until: date | None = None
    discount_type: DiscountType | None = None
    discount_value: Decimal | None = Field(None, ge=0, le=Decimal("999999999999.99"), max_digits=14, decimal_places=2)
    tax_rate: Decimal | None = Field(None, ge=0, le=100, max_digits=5, decimal_places=2)
    tax_label: str | None = Field(None, max_length=40)
    notes: str | None = Field(None, max_length=4000)
    terms: str | None = Field(None, max_length=4000)
    items: list[ItemIn] | None = Field(None, max_length=MAX_ITEMS)

    _clean = field_validator("tax_label", "notes", "terms", mode="before")(lambda cls, v: _blank(v))


class QuotationCreate(_Fields):
    title: str = Field(min_length=1, max_length=200)

    _title = field_validator("title", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)


class QuotationUpdate(_Fields):
    title: str | None = Field(None, min_length=1, max_length=200)

    _title = field_validator("title", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)


class StatusChange(BaseModel):
    status: Status


class FromTask(BaseModel):
    task_id: uuid.UUID
    draft: int = Field(0, ge=0, le=20)


class ItemOut(BaseModel):
    id: str
    position: int
    service_id: str | None
    service_code: str | None
    name: str
    description: str | None
    pricing: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal


class Customer(BaseModel):
    kind: Literal["client", "lead"] | None
    id: str | None
    name: str
    contact: str | None
    email: str | None
    phone: str | None


class QuotationItemOut(BaseModel):
    id: str
    code: str
    title: str
    status: str
    is_expired: bool
    customer: Customer
    currency: str
    language: str
    issue_date: date
    valid_until: date
    total: Decimal
    recurring_monthly: Decimal
    recurring_yearly: Decimal
    updated_at: datetime


class Company(BaseModel):
    name: str
    website: str | None
    email: str | None
    phone: str | None
    address: str | None


class QuotationDetail(QuotationItemOut):
    items: list[ItemOut]
    discount_type: str
    discount_value: Decimal
    tax_rate: Decimal
    tax_label: str | None
    subtotal: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    notes: str | None
    terms: str | None
    sent_at: datetime | None
    decided_at: datetime | None
    source_task: dict[str, str] | None
    company: Company
    created_at: datetime
    invoiced_percent: Decimal = Decimal("0")  # share already invoiced (Phase 10.3)
    emails: list[dict[str, Any]] = []          # sent to the client by email (Phase 11.3)
    warnings: list[str] = []


class QuotationPage(BaseModel):
    items: list[QuotationItemOut]
    total: int
    limit: int
    offset: int


# ---------- helpers ----------

def is_expired(q: Quotation, on: date) -> bool:
    return q.status == "sent" and q.valid_until < on


def customer(q: Quotation) -> dict[str, Any]:
    kind = "client" if q.client_id else "lead" if q.lead_id else None
    return {"kind": kind, "id": str(q.client_id or q.lead_id) if kind else None, "name": q.customer_name,
            "contact": q.customer_contact, "email": q.customer_email, "phone": q.customer_phone}


def item(q: Quotation, on: date) -> dict[str, Any]:
    return dict(id=str(q.id), code=q.code, title=q.title, status=q.status, is_expired=is_expired(q, on), customer=customer(q),
                currency=q.currency, language=q.language, issue_date=q.issue_date, valid_until=q.valid_until, total=q.total,
                recurring_monthly=q.recurring_monthly, recurring_yearly=q.recurring_yearly, updated_at=q.updated_at)


def detail(db: Session, q: Quotation, warnings: list[str] | None = None) -> dict[str, Any]:
    s = get_settings()
    src = db.get(AgentTask, q.source_task_id) if q.source_task_id else None
    return {
        **item(q, today()),
        "items": [dict(id=str(i.id), position=i.position, service_id=str(i.service_id) if i.service_id else None, service_code=i.service_code,
                       name=i.name, description=i.description, pricing=i.pricing, quantity=i.quantity, unit_price=i.unit_price,
                       line_total=i.line_total) for i in q.items],
        "discount_type": q.discount_type, "discount_value": q.discount_value, "tax_rate": q.tax_rate, "tax_label": q.tax_label,
        "subtotal": q.subtotal, "discount_amount": q.discount_amount, "tax_amount": q.tax_amount,
        "notes": q.notes, "terms": q.terms, "sent_at": q.sent_at, "decided_at": q.decided_at,
        "source_task": {"id": str(src.id), "code": src.code} if src else None,
        "company": {"name": s.company_name, "website": s.company_website or None, "email": s.company_email or None,
                    "phone": s.company_phone or None, "address": s.company_address or None},
        "created_at": q.created_at, "warnings": warnings or [],
        "emails": history(db, "quotation", q.id),
        "invoiced_percent": db.scalar(select(func.coalesce(func.sum(Invoice.quotation_percent), 0)).where(
            Invoice.quotation_id == q.id, Invoice.status != "cancelled")) or Decimal("0"),
    }


def snapshot(q: Quotation) -> dict[str, Any]:
    return {"title": q.title, "status": q.status, "customer": q.customer_name, "currency": q.currency, "total": str(q.total),
            "recurring_monthly": str(q.recurring_monthly), "items": len(q.items), "valid_until": q.valid_until.isoformat()}


def get_or_404(db: Session, quotation_id: str) -> Quotation:
    try:
        qid = uuid.UUID(quotation_id)
    except ValueError:
        raise problem(404, "quotation_not_found", "Quotation not found") from None
    q = db.get(Quotation, qid)
    if q is None:
        raise problem(404, "quotation_not_found", "Quotation not found")
    return q


def set_customer(db: Session, q: Any, client_id: uuid.UUID | None, lead_id: uuid.UUID | None) -> Client | Lead:
    if client_id and lead_id:
        raise problem(422, "customer_conflict", "Choose a client or a lead, not both", "client_id")
    if not client_id and not lead_id:
        raise problem(422, "customer_required", "Choose the client or lead this quotation is for", "client_id")
    who: Client | Lead | None = db.get(Client, client_id) if client_id else db.get(Lead, lead_id)
    if who is None:
        raise problem(422, "customer_not_found", "That client or lead no longer exists", "client_id" if client_id else "lead_id")
    q.client_id, q.lead_id = (who.id, None) if client_id else (None, who.id)
    q.customer_name, q.customer_contact, q.customer_email, q.customer_phone = who.name, who.contact_name, who.email, who.phone
    return who


def build_items(db: Session, q: Any, items: list[ItemIn], item_cls: type = QuotationItem) -> None:
    """Replace the lines. A catalog line takes its name, description, pricing and price (in the quotation's currency)
    from the service unless they are given."""
    q.items.clear()
    db.flush()
    for pos, it in enumerate(items, start=1):
        field = f"items.{pos - 1}"
        line = item_cls(position=pos, quantity=money(it.quantity))
        if it.service_id:
            s = db.get(Service, it.service_id)
            if s is None:
                raise problem(422, "service_not_found", "That service is no longer in the catalog", field)
            price = next((p.amount for p in s.prices if p.currency == q.currency), None)
            if it.unit_price is None and price is None:
                raise problem(422, "no_price_in_currency", f"{s.code} has no {q.currency} price: type the price or add it in the catalog", field)
            line.service_id, line.service_code = s.id, s.code
            line.name = it.name or (s.name_ar if q.language == "ar" and s.name_ar else s.name)
            line.description = it.description if it.description is not None else (" · ".join(s.includes or []) or None)
            line.pricing = it.pricing or s.pricing
            line.unit_price = money(it.unit_price if it.unit_price is not None else price)
        else:
            if not it.name:
                raise problem(422, "required", "Each line needs a name", f"{field}.name")
            if it.unit_price is None:
                raise problem(422, "required", "Each line needs a price", f"{field}.unit_price")
            line.name, line.description, line.pricing, line.unit_price = it.name, it.description, it.pricing or "fixed", money(it.unit_price)
        line.line_total = money(line.quantity * line.unit_price)
        q.items.append(line)


def compute(q: Any, recurring: bool = True) -> None:
    """Totals from the lines: subtotal − discount + tax. Monthly and yearly lines are also summed on their own so the
    print can say "then … per month"."""
    sub = money(sum((i.line_total for i in q.items), Decimal("0")))
    if q.discount_type == "percent":
        disc = money(sub * q.discount_value / 100)
    elif q.discount_type == "amount":
        if q.discount_value > sub:
            raise problem(422, "discount_too_large", "The discount is larger than the subtotal", "discount_value")
        disc = money(q.discount_value)
    else:
        q.discount_value = Decimal("0")
        disc = Decimal("0")
    tax = money((sub - disc) * q.tax_rate / 100)
    q.subtotal, q.discount_amount, q.tax_amount, q.total = sub, disc, tax, sub - disc + tax
    if not recurring:
        return
    q.recurring_monthly = money(sum((i.line_total for i in q.items if i.pricing == "monthly"), Decimal("0")))
    q.recurring_yearly = money(sum((i.line_total for i in q.items if i.pricing == "yearly"), Decimal("0")))


def apply(db: Session, q: Quotation, body: _Fields, fields: set[str], new: bool) -> None:
    for name in ("currency", "language", "issue_date", "valid_until", "discount_type", "discount_value", "tax_rate"):
        if name in fields and getattr(body, name) is None and not new:
            raise problem(422, "required", f"{name} can't be empty", name)
    if new or {"client_id", "lead_id"} & fields:
        who = set_customer(db, q, body.client_id, body.lead_id)
        if new:
            q.currency = body.currency or (who.currency if isinstance(who, Lead) else "EGP")
            q.language = body.language or (who.preferred_language if isinstance(who, Client) else "ar")
    if body.currency:
        q.currency = body.currency
    if body.language:
        q.language = body.language
    if new:
        q.issue_date = body.issue_date or today()
        q.valid_until = body.valid_until or q.issue_date + timedelta(days=DEFAULT_VALID_DAYS)
        q.discount_type, q.discount_value = body.discount_type or "none", body.discount_value or Decimal("0")
        q.tax_rate = body.tax_rate or Decimal("0")
        q.tax_label, q.notes = body.tax_label, body.notes
        q.terms = body.terms if "terms" in fields else DEFAULT_TERMS[q.language]
    else:
        for name in ("issue_date", "valid_until", "discount_type", "discount_value", "tax_rate"):
            if name in fields:
                setattr(q, name, getattr(body, name))
        for name in ("tax_label", "notes", "terms"):
            if name in fields:
                setattr(q, name, getattr(body, name))
    if q.valid_until < q.issue_date:
        raise problem(422, "valid_before_issue", "The validity date must be on or after the issue date", "valid_until")
    if q.discount_type == "percent" and q.discount_value > 100:
        raise problem(422, "discount_too_large", "A percentage discount can't be over 100", "discount_value")
    if "items" in fields or new:
        build_items(db, q, body.items or [])
    elif "currency" in fields and q.items:
        raise problem(422, "currency_with_items", "Send the lines again when you change the currency", "currency")
    compute(q)


# ---------- endpoints ----------

@router.get("", response_model=QuotationPage, summary="List quotations")
def list_quotations(
    q: str | None = Query(None, max_length=100),
    status: Literal["draft", "sent", "accepted", "rejected", "cancelled", "expired", "open"] | None = None,
    client_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    on = today()
    stmt = select(Quotation)
    if q:
        like = f"%{' '.join(q.split())}%"
        m = re.fullmatch(r"(?i)\s*(?:QUO-)?(\d{1,9})\s*", q)
        conds = [Quotation.title.ilike(like), Quotation.customer_name.ilike(like)]
        if m:
            conds.append(Quotation.number == int(m.group(1)))
        stmt = stmt.where(or_(*conds))
    if status == "expired":
        stmt = stmt.where(Quotation.status == "sent", Quotation.valid_until < on)
    elif status == "open":
        stmt = stmt.where(Quotation.status.in_(("draft", "sent")))
    elif status:
        stmt = stmt.where(Quotation.status == status)
    if client_id:
        stmt = stmt.where(Quotation.client_id == client_id)
    if lead_id:
        stmt = stmt.where(Quotation.lead_id == lead_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Quotation.number.desc()).limit(limit).offset(offset)).all()
    return {"items": [item(r, on) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{quotation_id}", response_model=QuotationDetail, summary="A quotation with its lines and totals")
def get_quotation(quotation_id: str, auth: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return detail(db, get_or_404(db, quotation_id))


@router.post("", response_model=QuotationDetail, status_code=201, summary="Write a quotation (as a draft)")
def create_quotation(body: QuotationCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    q = Quotation(title=body.title, status="draft", created_by_user_id=auth.user.id)
    apply(db, q, body, body.model_fields_set, new=True)
    db.add(q)
    db.flush()
    db.refresh(q)
    audit.record(db, "quotation.created", request=request, user=auth.user, entity_type="quotation", entity_id=q.id,
                 details={"code": q.code, **snapshot(q)})
    db.commit()
    db.refresh(q)
    return detail(db, q)


@router.patch("/{quotation_id}", response_model=QuotationDetail, summary="Change a draft quotation (lines replace the previous ones)")
def update_quotation(quotation_id: str, body: QuotationUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    q = get_or_404(db, quotation_id)
    if q.status != "draft":
        raise problem(409, "not_draft", "Only a draft can be changed: make a copy to revise it")
    fields = body.model_fields_set
    if "title" in fields:
        if body.title is None:
            raise problem(422, "required", "title can't be empty", "title")
        q.title = body.title
    before = snapshot(q)
    apply(db, q, body, fields, new=False)
    db.flush()
    after = snapshot(q)
    changes = {k: {"old": before[k], "new": after[k]} for k in after if before[k] != after[k]}
    audit.record(db, "quotation.updated", request=request, user=auth.user, entity_type="quotation", entity_id=q.id,
                 details={"code": q.code, "changes": changes, "fields": sorted(fields)})
    db.commit()
    db.refresh(q)
    return detail(db, q)


@router.post("/{quotation_id}/status", response_model=QuotationDetail, summary="Mark a quotation sent, accepted, rejected or cancelled")
def change_status(quotation_id: str, body: StatusChange, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    q = get_or_404(db, quotation_id)
    if body.status not in NEXT.get(q.status, ()):
        raise problem(409, "status_not_allowed", f"A {q.status} quotation can't become {body.status}", "status")
    if body.status == "sent" and (not q.items or q.total <= 0):
        raise problem(422, "empty_quotation", "Add at least one line with a price before marking it sent", "items")
    old = q.status
    q.status = body.status
    now = datetime.now(timezone.utc)
    if body.status == "sent":
        q.sent_at = now
    else:
        q.decided_at = now
    audit.record(db, f"quotation.{body.status}", request=request, user=auth.user, entity_type="quotation", entity_id=q.id,
                 details={"code": q.code, "old": old, "new": body.status, "customer": q.customer_name, "total": str(q.total),
                          "currency": q.currency})
    db.commit()
    db.refresh(q)
    return detail(db, q)


@router.post("/{quotation_id}/duplicate", response_model=QuotationDetail, status_code=201, summary="Copy a quotation into a new draft")
def duplicate_quotation(quotation_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    src = get_or_404(db, quotation_id)
    on = today()
    q = Quotation(title=src.title, status="draft", client_id=src.client_id, lead_id=src.lead_id, customer_name=src.customer_name,
                  customer_contact=src.customer_contact, customer_email=src.customer_email, customer_phone=src.customer_phone,
                  currency=src.currency, language=src.language, issue_date=on, valid_until=on + (src.valid_until - src.issue_date),
                  discount_type=src.discount_type, discount_value=src.discount_value, tax_rate=src.tax_rate, tax_label=src.tax_label,
                  notes=src.notes, terms=src.terms, source_task_id=src.source_task_id, created_by_user_id=auth.user.id)
    for i in src.items:
        q.items.append(QuotationItem(position=i.position, service_id=i.service_id, service_code=i.service_code, name=i.name,
                                     description=i.description, pricing=i.pricing, quantity=i.quantity, unit_price=i.unit_price,
                                     line_total=i.line_total))
    compute(q)
    db.add(q)
    db.flush()
    db.refresh(q)
    audit.record(db, "quotation.duplicated", request=request, user=auth.user, entity_type="quotation", entity_id=q.id,
                 details={"code": q.code, "from": src.code, **snapshot(q)})
    db.commit()
    db.refresh(q)
    return detail(db, q)


@router.delete("/{quotation_id}", status_code=204, summary="Delete a draft quotation")
def delete_quotation(quotation_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    q = get_or_404(db, quotation_id)
    if q.status != "draft":
        raise problem(409, "not_draft", "Only a draft can be deleted: cancel a sent quotation instead")
    audit.record(db, "quotation.deleted", request=request, user=auth.user, entity_type="quotation", entity_id=q.id,
                 details={"code": q.code, **snapshot(q)})
    db.delete(q)
    db.commit()
    return Response(status_code=204)


@router.post("/from-task", response_model=QuotationDetail, status_code=201, summary="Start a draft quotation from a Sales Manager draft")
def from_task(body: FromTask, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    """The lead comes from the task, the lines are the catalog services the draft names by code (SRV-0002…), priced
    from the catalog in the lead's currency. Nothing the AI wrote is taken as a price.
    warnings: "unknown_service:SRV-0099" (named but not in the catalog), "no_price:SRV-0006:SAR" (line added at 0),
    "no_services" (the draft names no catalog service)."""
    task = db.get(AgentTask, body.task_id)
    if task is None or task.status != "succeeded":
        raise problem(404, "task_not_found", "No finished AI task with this id", "task_id")
    agent = db.get(Agent, task.agent_id) if task.agent_id else None
    drafts = (task.report or {}).get("drafts") or []
    if agent is None or agent.key != "sales-manager" or body.draft >= len(drafts):
        raise problem(404, "draft_not_found", "This task has no such draft", "draft")
    lead = db.get(Lead, task.lead_id) if task.lead_id else None
    if lead is None:
        raise problem(422, "no_lead", "The task's lead no longer exists", "task_id")
    d = drafts[body.draft]
    content = str(d.get("content") or "")
    numbers = list(dict.fromkeys(int(n) for n in CODE_RE.findall(content)))
    services = {s.number: s for s in db.scalars(select(Service).where(Service.number.in_(numbers)))} if numbers else {}
    q = Quotation(title=(" ".join(str(d.get("title") or "").split()) or lead.name)[:200], status="draft",
                  source_task_id=task.id, created_by_user_id=auth.user.id, discount_type="none", discount_value=Decimal("0"),
                  tax_rate=Decimal("0"))
    set_customer(db, q, None, lead.id)
    q.currency, q.language = lead.currency, "ar" if ARABIC_RE.search(content) else "en"
    q.issue_date = today()
    q.valid_until = q.issue_date + timedelta(days=DEFAULT_VALID_DAYS)
    q.terms = DEFAULT_TERMS[q.language]
    warnings: list[str] = []
    lines: list[ItemIn] = []
    for n in numbers:
        s = services.get(n)
        if s is None:
            warnings.append(f"unknown_service:SRV-{n:04d}")
        elif not any(p.currency == q.currency for p in s.prices):
            warnings.append(f"no_price:{s.code}:{q.currency}")
            lines.append(ItemIn(service_id=s.id, unit_price=Decimal("0")))
        else:
            lines.append(ItemIn(service_id=s.id))
    if not numbers:
        warnings.append("no_services")
    build_items(db, q, lines)
    compute(q)
    db.add(q)
    db.flush()
    db.refresh(q)
    audit.record(db, "quotation.created", request=request, user=auth.user, entity_type="quotation", entity_id=q.id,
                 details={"code": q.code, "from_task": task.code, **snapshot(q)})
    db.commit()
    db.refresh(q)
    return detail(db, q, warnings)
