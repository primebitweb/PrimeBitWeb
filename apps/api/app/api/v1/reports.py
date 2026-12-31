"""Reports. Financial (Phase 10.4) and lead generation (Phase 13.3, GET /reports/leads, permission leads.read).

Financial reports (Phase 10.4): one read-only summary of money for a period.

Permission: finance.reports. Every amount is per currency and never converted, so each figure is real money.
- collected: payments received in the period (by payment date)
- invoiced: invoices issued in the period (by invoice date; cancelled ones don't count)
- owed / overdue: what issued invoices still owe today (not limited to the period)
- quotations: written in the period (by quotation date), and how they ended
- services: what was sold in quotations accepted in the period (by decision date)
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.api.v1.quotations import money, problem, today
from app.core.config import get_settings
from app.core.deps import AuthContext, get_db, require_permission
from app.models import Invoice, Payment, Quotation, QuotationItem

router = APIRouter(prefix="/reports", tags=["reports"])

READ = require_permission("finance.reports")
MAX_DAYS = 366 * 3
TOP = 10


class FinanceReport(BaseModel):
    period: dict[str, date]
    currencies: list[str]
    totals: dict[str, dict[str, Decimal]]                # currency → collected, invoiced, owed, overdue
    months: list[str]                                    # every month of the period, "2026-12"
    collected_by_month: dict[str, dict[str, Decimal]]    # currency → month → amount
    invoiced_by_month: dict[str, dict[str, Decimal]]
    owed_by_customer: list[dict[str, Any]]
    quotations: dict[str, Any]
    top_services: list[dict[str, Any]]
    payment_methods: list[dict[str, Any]]


def _months(start: date, end: date) -> list[str]:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _nested(rows: Any) -> dict[str, dict[str, Decimal]]:
    out: dict[str, dict[str, Decimal]] = {}
    for cur, key, amount in rows:
        out.setdefault(cur, {})[key] = Decimal(amount)
    return out


@router.get("/finance", response_model=FinanceReport, summary="Money for a period: collected, invoiced, owed, quotations, services")
def finance_report(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    auth: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    on = today()
    end = date_to or on
    if date_from is not None:
        start = date_from
    else:  # the last 12 months, whole months
        y, m = (end.year, end.month - 11) if end.month > 11 else (end.year - 1, end.month + 1)
        start = date(y, m, 1)
    if start > end:
        raise problem(422, "period_invalid", "The start date must be on or before the end date", "from")
    if (end - start).days > MAX_DAYS:
        raise problem(422, "period_too_long", "Choose a period of at most 3 years", "from")

    issued = Invoice.status == "issued"
    left = Invoice.total - Invoice.amount_paid
    pay_month = func.to_char(Payment.paid_on, "YYYY-MM")
    inv_month = func.to_char(Invoice.issue_date, "YYYY-MM")

    collected = _nested(db.execute(
        select(Invoice.currency, pay_month, func.sum(Payment.amount)).join(Invoice, Invoice.id == Payment.invoice_id)
        .where(Payment.paid_on.between(start, end)).group_by(Invoice.currency, pay_month)).all())
    invoiced = _nested(db.execute(
        select(Invoice.currency, inv_month, func.sum(Invoice.total))
        .where(issued, Invoice.issue_date.between(start, end)).group_by(Invoice.currency, inv_month)).all())
    owed = dict(db.execute(select(Invoice.currency, func.sum(left)).where(issued, left > 0).group_by(Invoice.currency)).all())
    overdue = dict(db.execute(select(Invoice.currency, func.sum(left)).where(issued, left > 0, Invoice.due_date < on)
                              .group_by(Invoice.currency)).all())

    # who owes the most (today), per currency
    who = db.execute(
        select(Invoice.customer_name, Invoice.client_id, Invoice.lead_id, Invoice.currency, func.sum(left),
               func.sum(case((Invoice.due_date < on, left), else_=0)), func.count(), func.min(Invoice.due_date))
        .where(issued, left > 0)
        .group_by(Invoice.customer_name, Invoice.client_id, Invoice.lead_id, Invoice.currency)
        .order_by(func.sum(case((Invoice.due_date < on, left), else_=0)).desc(), func.sum(left).desc()).limit(TOP * 2)).all()
    owed_by_customer = [
        {"name": n, "kind": "client" if c else "lead" if lead else None, "id": str(c or lead) if (c or lead) else None, "currency": cur,
         "owed": money(o), "overdue": money(od), "invoices": k, "oldest_due": d}
        for n, c, lead, cur, o, od, k, d in who][:TOP]

    # quotations written in the period, and how they ended
    qrows = db.execute(select(Quotation.status, func.count()).where(Quotation.issue_date.between(start, end))
                       .group_by(Quotation.status)).all()
    by_status = {s: n for s, n in qrows}
    accepted, rejected = by_status.get("accepted", 0), by_status.get("rejected", 0)
    accepted_value = dict(db.execute(select(Quotation.currency, func.sum(Quotation.total))
                                     .where(Quotation.status == "accepted", Quotation.issue_date.between(start, end))
                                     .group_by(Quotation.currency)).all())
    quotations = {
        "written": sum(by_status.values()),
        "by_status": {s: by_status.get(s, 0) for s in ("draft", "sent", "accepted", "rejected", "cancelled")},
        "win_rate": round(accepted * 100 / (accepted + rejected)) if accepted + rejected else None,
        "accepted_value": accepted_value,
    }

    # what was sold: lines of quotations accepted in the period
    tz = get_settings().company_tz
    a, b = datetime.combine(start, time.min, tz), datetime.combine(end + timedelta(days=1), time.min, tz)
    label = func.coalesce(QuotationItem.service_code, "")
    srows = db.execute(
        select(label, func.min(QuotationItem.name), Quotation.currency, func.sum(QuotationItem.line_total), func.count(func.distinct(Quotation.id)))
        .join(Quotation, Quotation.id == QuotationItem.quotation_id)
        .where(Quotation.status == "accepted", Quotation.decided_at >= a, Quotation.decided_at < b)
        .group_by(label, Quotation.currency, case((QuotationItem.service_code.is_(None), QuotationItem.name), else_=""))
        .order_by(func.sum(QuotationItem.line_total).desc()).limit(TOP * 2)).all()
    top_services = [{"code": c or None, "name": n, "currency": cur, "amount": Decimal(v), "quotations": k} for c, n, cur, v, k in srows][:TOP]

    methods = db.execute(
        select(Payment.method, Invoice.currency, func.sum(Payment.amount), func.count())
        .join(Invoice, Invoice.id == Payment.invoice_id).where(Payment.paid_on.between(start, end))
        .group_by(Payment.method, Invoice.currency).order_by(func.sum(Payment.amount).desc())).all()
    payment_methods = [{"method": m, "currency": cur, "amount": Decimal(v), "payments": k} for m, cur, v, k in methods]

    currencies = sorted(set(collected) | set(invoiced) | set(owed) | set(accepted_value) | {r["currency"] for r in top_services})
    totals = {c: {"collected": money(sum(collected.get(c, {}).values(), Decimal("0"))),
                  "invoiced": money(sum(invoiced.get(c, {}).values(), Decimal("0"))),
                  "owed": money(owed.get(c, 0)), "overdue": money(overdue.get(c, 0))} for c in currencies}
    return {"period": {"from": start, "to": end}, "currencies": currencies, "totals": totals, "months": _months(start, end),
            "collected_by_month": collected, "invoiced_by_month": invoiced, "owed_by_customer": owed_by_customer,
            "quotations": quotations, "top_services": top_services, "payment_methods": payment_methods}


# ---------- lead generation (Phase 13.3) ----------

LEADS_READ = require_permission("leads.read")


@router.get("/leads", summary="Lead generation: found, contacted, replied, won; messages; campaigns; industries and cities")
def leads_report(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    auth: AuthContext = Depends(LEADS_READ),
    db: Session = Depends(get_db),
) -> dict:
    from app.core.lead_report import build

    end = date_to or today()
    start = date_from or end - timedelta(days=29)
    if start > end:
        raise problem(422, "period_invalid", "The start date must be on or before the end date", "from")
    if (end - start).days > MAX_DAYS:
        raise problem(422, "period_too_long", "Choose a period of at most 3 years", "from")
    return build(db, get_settings(), start, end)
