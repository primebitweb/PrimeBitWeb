"""Invoices and payments (Phase 10.3).

Read: invoices.read · Change (invoices and payments): invoices.manage. Invoices are internal records, not official
e-invoices. A draft can be changed or deleted; an issued invoice is locked and can only be cancelled while nothing
was paid on it. Totals and the amount paid are computed here; a payment can't exceed what is left to pay.
An invoice can be made from an accepted quotation, in full or as a payment stage (e.g. 50%); the stages of one
quotation can't add up to more than 100%. Every change is audited.
"""

import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.v1.quotations import (
    Company,
    Currency,
    Customer,
    DiscountType,
    ItemIn,
    ItemOut,
    Language,
    _blank,
    build_items,
    compute,
    customer,
    money,
    problem,
    set_customer,
    today,
)
from app.core import audit
from app.core.config import get_settings
from app.core.deps import AuthContext, get_db, require_permission
from app.core.documents_email import history
from app.models import Invoice, InvoiceItem, Payment, Quotation

router = APIRouter(prefix="/invoices", tags=["invoices"])

READ = require_permission("invoices.read")
MANAGE = require_permission("invoices.manage")

Method = Literal["bank_transfer", "instapay", "vodafone_cash", "cash", "card", "paypal", "cheque", "other"]
DEFAULT_DUE_DAYS = 7
HUNDRED = Decimal("100")

DEFAULT_TERMS = {
    "ar": "برجاء السداد قبل تاريخ الاستحقاق، مع ذكر رقم الفاتورة في التحويل.",
    "en": "Please pay by the due date and quote the invoice number with your payment.",
}
STAGE_NAME = {
    "ar": "دفعة {p}% من عرض السعر {code}: {title}",
    "en": "Payment of {p}% of quotation {code}: {title}",
}


# ---------- schemas ----------

class _Fields(BaseModel):
    client_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None
    currency: Currency | None = None
    language: Language | None = None
    issue_date: date | None = None
    due_date: date | None = None
    discount_type: DiscountType | None = None
    discount_value: Decimal | None = Field(None, ge=0, le=Decimal("999999999999.99"), max_digits=14, decimal_places=2)
    tax_rate: Decimal | None = Field(None, ge=0, le=100, max_digits=5, decimal_places=2)
    tax_label: str | None = Field(None, max_length=40)
    notes: str | None = Field(None, max_length=4000)
    terms: str | None = Field(None, max_length=4000)
    items: list[ItemIn] | None = Field(None, max_length=50)

    _clean = field_validator("tax_label", "notes", "terms", mode="before")(lambda cls, v: _blank(v))


class InvoiceCreate(_Fields):
    title: str = Field(min_length=1, max_length=200)

    _title = field_validator("title", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)


class InvoiceUpdate(_Fields):
    title: str | None = Field(None, min_length=1, max_length=200)

    _title = field_validator("title", mode="before")(lambda cls, v: " ".join(v.split()) if isinstance(v, str) else v)


class FromQuotation(BaseModel):
    quotation_id: uuid.UUID
    percent: Decimal = Field(HUNDRED, gt=0, le=100, max_digits=5, decimal_places=2)


class PaymentIn(BaseModel):
    amount: Decimal = Field(gt=0, le=Decimal("999999999999.99"), max_digits=14, decimal_places=2)
    paid_on: date | None = None
    method: Method
    reference: str | None = Field(None, max_length=120)
    note: str | None = Field(None, max_length=500)

    _clean = field_validator("reference", "note", mode="before")(lambda cls, v: _blank(v))


class PaymentOut(BaseModel):
    id: str
    amount: Decimal
    paid_on: date
    method: str
    reference: str | None
    note: str | None
    created_at: datetime


class InvoiceItemOut(BaseModel):
    id: str
    code: str
    title: str
    status: str
    payment_state: Literal["unpaid", "partial", "paid"] | None
    is_overdue: bool
    customer: Customer
    currency: str
    language: str
    issue_date: date
    due_date: date
    total: Decimal
    amount_paid: Decimal
    balance: Decimal
    quotation: dict[str, str] | None
    updated_at: datetime


class InvoiceDetail(InvoiceItemOut):
    items: list[ItemOut]
    payments: list[PaymentOut]
    quotation_percent: Decimal | None
    discount_type: str
    discount_value: Decimal
    tax_rate: Decimal
    tax_label: str | None
    subtotal: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    notes: str | None
    terms: str | None
    payment_info: str | None
    issued_at: datetime | None
    cancelled_at: datetime | None
    company: Company
    created_at: datetime
    emails: list[dict[str, Any]] = []   # sent to the client by email (Phase 11.3)


class InvoicePage(BaseModel):
    items: list[InvoiceItemOut]
    total: int
    limit: int
    offset: int
    owed: dict[str, Decimal]       # what issued invoices still owe, per currency
    overdue: dict[str, Decimal]    # of which past the due date


# ---------- helpers ----------

def payment_state(i: Invoice) -> str | None:
    if i.status != "issued":
        return None
    if i.amount_paid >= i.total:
        return "paid"
    return "partial" if i.amount_paid > 0 else "unpaid"


def is_overdue(i: Invoice, on: date) -> bool:
    return i.status == "issued" and i.amount_paid < i.total and i.due_date < on


def item(db: Session, i: Invoice, on: date) -> dict[str, Any]:
    q = db.get(Quotation, i.quotation_id) if i.quotation_id else None
    return dict(id=str(i.id), code=i.code, title=i.title, status=i.status, payment_state=payment_state(i), is_overdue=is_overdue(i, on),
                customer=customer(i), currency=i.currency, language=i.language, issue_date=i.issue_date, due_date=i.due_date,
                total=i.total, amount_paid=i.amount_paid, balance=i.balance,
                quotation={"id": str(q.id), "code": q.code} if q else None, updated_at=i.updated_at)


def detail(db: Session, i: Invoice) -> dict[str, Any]:
    s = get_settings()
    return {
        **item(db, i, today()),
        "items": [dict(id=str(x.id), position=x.position, service_id=str(x.service_id) if x.service_id else None, service_code=x.service_code,
                       name=x.name, description=x.description, pricing=x.pricing, quantity=x.quantity, unit_price=x.unit_price,
                       line_total=x.line_total) for x in i.items],
        "payments": [dict(id=str(p.id), amount=p.amount, paid_on=p.paid_on, method=p.method, reference=p.reference, note=p.note,
                          created_at=p.created_at) for p in i.payments],
        "quotation_percent": i.quotation_percent,
        "discount_type": i.discount_type, "discount_value": i.discount_value, "tax_rate": i.tax_rate, "tax_label": i.tax_label,
        "subtotal": i.subtotal, "discount_amount": i.discount_amount, "tax_amount": i.tax_amount,
        "notes": i.notes, "terms": i.terms, "payment_info": s.company_payment_info or None,
        "issued_at": i.issued_at, "cancelled_at": i.cancelled_at,
        "company": {"name": s.company_name, "website": s.company_website or None, "email": s.company_email or None,
                    "phone": s.company_phone or None, "address": s.company_address or None},
        "created_at": i.created_at,
        "emails": history(db, "invoice", i.id),
    }


def snapshot(i: Invoice) -> dict[str, Any]:
    return {"title": i.title, "status": i.status, "customer": i.customer_name, "currency": i.currency, "total": str(i.total),
            "amount_paid": str(i.amount_paid), "items": len(i.items), "due_date": i.due_date.isoformat()}


def get_or_404(db: Session, invoice_id: str, lock: bool = False) -> Invoice:
    try:
        iid = uuid.UUID(invoice_id)
    except ValueError:
        raise problem(404, "invoice_not_found", "Invoice not found") from None
    inv = db.get(Invoice, iid, with_for_update=lock)
    if inv is None:
        raise problem(404, "invoice_not_found", "Invoice not found")
    return inv


def apply(db: Session, inv: Invoice, body: _Fields, fields: set[str], new: bool) -> None:
    for name in ("currency", "language", "issue_date", "due_date", "discount_type", "discount_value", "tax_rate"):
        if name in fields and getattr(body, name) is None and not new:
            raise problem(422, "required", f"{name} can't be empty", name)
    if new or {"client_id", "lead_id"} & fields:
        who = set_customer(db, inv, body.client_id, body.lead_id)
        if new:
            inv.currency = body.currency or getattr(who, "currency", None) or "EGP"
            inv.language = body.language or getattr(who, "preferred_language", None) or "ar"
    if body.currency:
        inv.currency = body.currency
    if body.language:
        inv.language = body.language
    if new:
        inv.issue_date = body.issue_date or today()
        inv.due_date = body.due_date or inv.issue_date + timedelta(days=DEFAULT_DUE_DAYS)
        inv.discount_type, inv.discount_value = body.discount_type or "none", body.discount_value or Decimal("0")
        inv.tax_rate = body.tax_rate or Decimal("0")
        inv.tax_label, inv.notes = body.tax_label, body.notes
        inv.terms = body.terms if "terms" in fields else DEFAULT_TERMS[inv.language]
    else:
        for name in ("issue_date", "due_date", "discount_type", "discount_value", "tax_rate", "tax_label", "notes", "terms"):
            if name in fields:
                setattr(inv, name, getattr(body, name))
    if inv.due_date < inv.issue_date:
        raise problem(422, "due_before_issue", "The due date must be on or after the invoice date", "due_date")
    if inv.discount_type == "percent" and inv.discount_value > 100:
        raise problem(422, "discount_too_large", "A percentage discount can't be over 100", "discount_value")
    if "items" in fields or new:
        build_items(db, inv, body.items or [], InvoiceItem)
    elif "currency" in fields and inv.items:
        raise problem(422, "currency_with_items", "Send the lines again when you change the currency", "currency")
    compute(inv, recurring=False)


def invoiced_percent(db: Session, quotation_id: uuid.UUID) -> Decimal:
    """How much of a quotation is already invoiced (cancelled invoices don't count)."""
    return db.scalar(select(func.coalesce(func.sum(Invoice.quotation_percent), 0)).where(
        Invoice.quotation_id == quotation_id, Invoice.status != "cancelled")) or Decimal("0")


def recount_paid(inv: Invoice) -> None:
    inv.amount_paid = money(sum((p.amount for p in inv.payments), Decimal("0")))


# ---------- endpoints ----------

@router.get("", response_model=InvoicePage, summary="List invoices, with what is still owed")
def list_invoices(
    q: str | None = Query(None, max_length=100),
    status: Literal["draft", "issued", "cancelled", "open", "unpaid", "partial", "paid", "overdue"] | None = None,
    client_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
    quotation_id: uuid.UUID | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    on = today()
    stmt = select(Invoice)
    if q:
        like = f"%{' '.join(q.split())}%"
        m = re.fullmatch(r"(?i)\s*(?:INV-)?(\d{1,9})\s*", q)
        conds = [Invoice.title.ilike(like), Invoice.customer_name.ilike(like)]
        if m:
            conds.append(Invoice.number == int(m.group(1)))
        stmt = stmt.where(or_(*conds))
    issued, unpaid_left = Invoice.status == "issued", Invoice.amount_paid < Invoice.total
    if status in ("draft", "issued", "cancelled"):
        stmt = stmt.where(Invoice.status == status)
    elif status == "open":
        stmt = stmt.where(issued, unpaid_left)
    elif status == "unpaid":
        stmt = stmt.where(issued, unpaid_left, Invoice.amount_paid == 0)
    elif status == "partial":
        stmt = stmt.where(issued, unpaid_left, Invoice.amount_paid > 0)
    elif status == "paid":
        stmt = stmt.where(issued, Invoice.amount_paid >= Invoice.total)
    elif status == "overdue":
        stmt = stmt.where(issued, unpaid_left, Invoice.due_date < on)
    for col, val in ((Invoice.client_id, client_id), (Invoice.lead_id, lead_id), (Invoice.quotation_id, quotation_id)):
        if val:
            stmt = stmt.where(col == val)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Invoice.number.desc()).limit(limit).offset(offset)).all()
    left = Invoice.total - Invoice.amount_paid
    owed = dict(db.execute(select(Invoice.currency, func.sum(left)).where(issued, unpaid_left).group_by(Invoice.currency)).all())
    overdue = dict(db.execute(select(Invoice.currency, func.sum(left)).where(issued, unpaid_left, Invoice.due_date < on)
                              .group_by(Invoice.currency)).all())
    return {"items": [item(db, r, on) for r in rows], "total": total, "limit": limit, "offset": offset, "owed": owed, "overdue": overdue}


@router.get("/{invoice_id}", response_model=InvoiceDetail, summary="An invoice with its lines, payments and balance")
def get_invoice(invoice_id: str, auth: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return detail(db, get_or_404(db, invoice_id))


@router.post("", response_model=InvoiceDetail, status_code=201, summary="Write an invoice (as a draft)")
def create_invoice(body: InvoiceCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    inv = Invoice(title=body.title, status="draft", created_by_user_id=auth.user.id, amount_paid=Decimal("0"))
    apply(db, inv, body, body.model_fields_set, new=True)
    db.add(inv)
    db.flush()
    db.refresh(inv)
    audit.record(db, "invoice.created", request=request, user=auth.user, entity_type="invoice", entity_id=inv.id,
                 details={"code": inv.code, **snapshot(inv)})
    db.commit()
    db.refresh(inv)
    return detail(db, inv)


@router.post("/from-quotation", response_model=InvoiceDetail, status_code=201, summary="Invoice an accepted quotation, in full or as a stage")
def from_quotation(body: FromQuotation, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    """100% copies the quotation's lines, discount and tax. A smaller percent makes one line for that share of the
    quotation (before tax, with the quotation's tax rate). The last stage takes exactly what is left, so the stages
    always add up to the quotation, to the cent."""
    q = db.get(Quotation, body.quotation_id, with_for_update=True)
    if q is None:
        raise problem(404, "quotation_not_found", "Quotation not found", "quotation_id")
    if q.status != "accepted":
        raise problem(409, "quotation_not_accepted", "Only an accepted quotation can be invoiced", "quotation_id")
    done = invoiced_percent(db, q.id)
    if done + body.percent > HUNDRED:
        raise problem(422, "over_invoiced", f"{done}% of this quotation is already invoiced: {HUNDRED - done}% is left", "percent")
    on = today()
    inv = Invoice(title=q.title, status="draft", client_id=q.client_id, lead_id=q.lead_id, customer_name=q.customer_name,
                  customer_contact=q.customer_contact, customer_email=q.customer_email, customer_phone=q.customer_phone,
                  quotation_id=q.id, quotation_percent=money(body.percent), currency=q.currency, language=q.language,
                  issue_date=on, due_date=on + timedelta(days=DEFAULT_DUE_DAYS), tax_rate=q.tax_rate, tax_label=q.tax_label,
                  terms=DEFAULT_TERMS[q.language], amount_paid=Decimal("0"), created_by_user_id=auth.user.id)
    if body.percent == HUNDRED:
        inv.discount_type, inv.discount_value = q.discount_type, q.discount_value
        for x in q.items:
            inv.items.append(InvoiceItem(position=x.position, service_id=x.service_id, service_code=x.service_code, name=x.name,
                                         description=x.description, pricing=x.pricing, quantity=x.quantity, unit_price=x.unit_price,
                                         line_total=x.line_total))
    else:
        net = q.subtotal - q.discount_amount
        if done + body.percent == HUNDRED:   # the last stage: exactly what is left
            before = db.scalar(select(func.coalesce(func.sum(Invoice.subtotal - Invoice.discount_amount), 0)).where(
                Invoice.quotation_id == q.id, Invoice.status != "cancelled")) or Decimal("0")
            share = money(net - before)
        else:
            share = money(net * body.percent / HUNDRED)
        p = f"{body.percent.normalize():f}"
        inv.discount_type, inv.discount_value = "none", Decimal("0")
        inv.items.append(InvoiceItem(position=1, name=STAGE_NAME[q.language].format(p=p, code=q.code, title=q.title)[:200],
                                     pricing="fixed", quantity=Decimal("1"), unit_price=share, line_total=share))
    compute(inv, recurring=False)
    db.add(inv)
    db.flush()
    db.refresh(inv)
    audit.record(db, "invoice.created", request=request, user=auth.user, entity_type="invoice", entity_id=inv.id,
                 details={"code": inv.code, "quotation": q.code, "percent": str(body.percent), **snapshot(inv)})
    db.commit()
    db.refresh(inv)
    return detail(db, inv)


@router.patch("/{invoice_id}", response_model=InvoiceDetail, summary="Change a draft invoice (lines replace the previous ones)")
def update_invoice(invoice_id: str, body: InvoiceUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    inv = get_or_404(db, invoice_id)
    if inv.status != "draft":
        raise problem(409, "not_draft", "Only a draft can be changed")
    fields = body.model_fields_set
    if "title" in fields:
        if body.title is None:
            raise problem(422, "required", "title can't be empty", "title")
        inv.title = body.title
    before = snapshot(inv)
    apply(db, inv, body, fields, new=False)
    db.flush()
    after = snapshot(inv)
    audit.record(db, "invoice.updated", request=request, user=auth.user, entity_type="invoice", entity_id=inv.id,
                 details={"code": inv.code, "changes": {k: {"old": before[k], "new": after[k]} for k in after if before[k] != after[k]},
                          "fields": sorted(fields)})
    db.commit()
    db.refresh(inv)
    return detail(db, inv)


@router.post("/{invoice_id}/issue", response_model=InvoiceDetail, summary="Issue a draft invoice (it can't be edited after this)")
def issue_invoice(invoice_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    inv = get_or_404(db, invoice_id)
    if inv.status != "draft":
        raise problem(409, "not_draft", "Only a draft can be issued")
    if not inv.items or inv.total <= 0:
        raise problem(422, "empty_invoice", "Add at least one line with a price before issuing", "items")
    inv.status, inv.issued_at = "issued", datetime.now(timezone.utc)
    audit.record(db, "invoice.issued", request=request, user=auth.user, entity_type="invoice", entity_id=inv.id,
                 details={"code": inv.code, "customer": inv.customer_name, "total": str(inv.total), "currency": inv.currency,
                          "due_date": inv.due_date.isoformat()})
    db.commit()
    db.refresh(inv)
    return detail(db, inv)


@router.post("/{invoice_id}/cancel", response_model=InvoiceDetail, summary="Cancel an invoice nothing was paid on")
def cancel_invoice(invoice_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    inv = get_or_404(db, invoice_id, lock=True)
    if inv.status == "cancelled":
        raise problem(409, "already_cancelled", "This invoice is already cancelled")
    if inv.payments:
        raise problem(409, "has_payments", "Payments were recorded on this invoice: remove them first if they were a mistake")
    old = inv.status
    inv.status, inv.cancelled_at = "cancelled", datetime.now(timezone.utc)
    audit.record(db, "invoice.cancelled", request=request, user=auth.user, entity_type="invoice", entity_id=inv.id,
                 details={"code": inv.code, "old": old, "total": str(inv.total), "currency": inv.currency})
    db.commit()
    db.refresh(inv)
    return detail(db, inv)


@router.post("/{invoice_id}/duplicate", response_model=InvoiceDetail, status_code=201, summary="Copy an invoice into a new draft (e.g. next month)")
def duplicate_invoice(invoice_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    src = get_or_404(db, invoice_id)
    on = today()
    inv = Invoice(title=src.title, status="draft", client_id=src.client_id, lead_id=src.lead_id, customer_name=src.customer_name,
                  customer_contact=src.customer_contact, customer_email=src.customer_email, customer_phone=src.customer_phone,
                  currency=src.currency, language=src.language, issue_date=on, due_date=on + (src.due_date - src.issue_date),
                  discount_type=src.discount_type, discount_value=src.discount_value, tax_rate=src.tax_rate, tax_label=src.tax_label,
                  notes=src.notes, terms=src.terms, amount_paid=Decimal("0"), created_by_user_id=auth.user.id)
    for x in src.items:
        inv.items.append(InvoiceItem(position=x.position, service_id=x.service_id, service_code=x.service_code, name=x.name,
                                     description=x.description, pricing=x.pricing, quantity=x.quantity, unit_price=x.unit_price,
                                     line_total=x.line_total))
    compute(inv, recurring=False)
    db.add(inv)
    db.flush()
    db.refresh(inv)
    audit.record(db, "invoice.duplicated", request=request, user=auth.user, entity_type="invoice", entity_id=inv.id,
                 details={"code": inv.code, "from": src.code, **snapshot(inv)})
    db.commit()
    db.refresh(inv)
    return detail(db, inv)


@router.delete("/{invoice_id}", status_code=204, summary="Delete a draft invoice")
def delete_invoice(invoice_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    inv = get_or_404(db, invoice_id)
    if inv.status != "draft":
        raise problem(409, "not_draft", "Only a draft can be deleted: cancel an issued invoice instead")
    audit.record(db, "invoice.deleted", request=request, user=auth.user, entity_type="invoice", entity_id=inv.id,
                 details={"code": inv.code, **snapshot(inv)})
    db.delete(inv)
    db.commit()
    return Response(status_code=204)


@router.post("/{invoice_id}/payments", response_model=InvoiceDetail, status_code=201, summary="Record a payment received")
def add_payment(invoice_id: str, body: PaymentIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    inv = get_or_404(db, invoice_id, lock=True)
    if inv.status != "issued":
        raise problem(409, "not_issued", "Payments are recorded on issued invoices only")
    paid_on = body.paid_on or today()
    if paid_on > today():
        raise problem(422, "future_date", "A payment can't be dated in the future", "paid_on")
    if body.amount > inv.balance:
        raise problem(422, "overpayment", f"Only {inv.balance} {inv.currency} is left to pay on this invoice", "amount")
    p = Payment(invoice_id=inv.id, amount=money(body.amount), paid_on=paid_on, method=body.method, reference=body.reference,
                note=body.note, recorded_by_user_id=auth.user.id)
    inv.payments.append(p)
    recount_paid(inv)
    db.flush()
    audit.record(db, "payment.recorded", request=request, user=auth.user, entity_type="invoice", entity_id=inv.id,
                 details={"code": inv.code, "amount": str(p.amount), "currency": inv.currency, "method": p.method,
                          "paid_on": paid_on.isoformat(), "reference": p.reference, "balance": str(inv.balance)})
    db.commit()
    db.refresh(inv)
    return detail(db, inv)


@router.delete("/{invoice_id}/payments/{payment_id}", response_model=InvoiceDetail, summary="Remove a payment recorded by mistake")
def delete_payment(invoice_id: str, payment_id: uuid.UUID, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    inv = get_or_404(db, invoice_id, lock=True)
    p = db.get(Payment, payment_id)
    if p is None or p.invoice_id != inv.id:
        raise problem(404, "payment_not_found", "Payment not found")
    details = {"code": inv.code, "amount": str(p.amount), "currency": inv.currency, "method": p.method,
               "paid_on": p.paid_on.isoformat(), "reference": p.reference}
    inv.payments.remove(p)
    recount_paid(inv)
    audit.record(db, "payment.deleted", request=request, user=auth.user, entity_type="invoice", entity_id=inv.id,
                 details={**details, "balance": str(inv.balance)})
    db.commit()
    db.refresh(inv)
    return detail(db, inv)
