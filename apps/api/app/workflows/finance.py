"""Phase 11.1: finance steps for workflows — the platform does them, no AI and no tokens.

- check: overdue invoices, invoices due soon, sent quotations that expire soon or expired yesterday. The report is
  written here in English and Arabic, so a notice can quote it as is.
- monthly_invoices: for every plan billed last month (an issued invoice whose lines are all monthly), a draft
  invoice for this month. Drafts only: nothing is issued or sent; the CEO reviews and issues them. A plan is copied
  once per month, so a run that is repeated never makes a second draft.

Both act for the workflow's owner and need their permission (invoices.read / invoices.manage).
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import Settings
from app.models import Invoice, InvoiceItem, Quotation, User

MAX_LINES = 8  # per section, so a notice stays short
LTR, FSI, POP = "\u2066", "\u2068", "\u2069"  # Unicode isolates: amounts and codes keep their order inside Arabic text


def iso(text: str, lang: str, ltr: bool = True) -> str:
    """Wrap a code, name or amount so it stays in order inside an Arabic line (no change in English)."""
    return f"{LTR if ltr else FSI}{text}{POP}" if lang == "ar" else text


def _fail(code: str, message: str) -> Exception:
    from app.workflows.engine import StepFailed  # the engine imports this module

    return StepFailed(code, message)


def _require(db: Session, owner: User | None, permission: str) -> None:
    from app.workflows.engine import _user_can

    if owner is None or not owner.is_active:
        raise _fail("no_owner", "This workflow has no active owner: turn it on again")
    if not _user_can(db, owner, permission):
        raise _fail("permission_denied", f"The workflow's owner can't do this ({permission} needed)")


def amount(v: Decimal, currency: str) -> str:
    q = Decimal(v).quantize(Decimal("0.01"))
    s = f"{q:,.2f}"
    return f"{s[:-3] if s.endswith('.00') else s} {currency}"


def _sums(rows: list[tuple[str, Decimal]]) -> str:
    by: dict[str, Decimal] = {}
    for cur, v in rows:
        by[cur] = by.get(cur, Decimal("0")) + v
    return " + ".join(amount(v, c) for c, v in sorted(by.items()))


def _section(title: str, lines: list[str]) -> str:
    more = len(lines) - MAX_LINES
    body = "\n".join(f"• {x}" for x in lines[:MAX_LINES])
    return f"{title}\n{body}" + (f"\n• +{more}" if more > 0 else "")


def check(db: Session, settings: Settings, step: Any, owner: User | None) -> dict[str, Any]:
    _require(db, owner, "invoices.read")
    today = datetime.now(settings.company_tz).date()
    soon = today + timedelta(days=step.due_days)
    open_inv = select(Invoice).where(Invoice.status == "issued", Invoice.amount_paid < Invoice.total)
    overdue = db.scalars(open_inv.where(Invoice.due_date < today).order_by(Invoice.due_date, Invoice.number)).all()
    due_soon = db.scalars(open_inv.where(Invoice.due_date.between(today, soon)).order_by(Invoice.due_date, Invoice.number)).all()
    sent = select(Quotation).where(Quotation.status == "sent")
    expiring = db.scalars(sent.where(Quotation.valid_until.between(today, soon)).order_by(Quotation.valid_until)).all()
    expired = db.scalars(sent.where(Quotation.valid_until == today - timedelta(days=1)).order_by(Quotation.number)).all()

    def inv_line(i: Invoice, lang: str) -> str:
        left = iso(amount(i.total - i.amount_paid, i.currency), lang)
        if i.due_date < today:
            late = (today - i.due_date).days
            when = f"{late} day(s) late" if lang == "en" else f"متأخرة {late} يوم"
        else:
            when = f"due {i.due_date.isoformat()}" if lang == "en" else f"تستحق {iso(i.due_date.isoformat(), lang)}"
        return f"{iso(i.code, lang)} · {iso(i.customer_name, lang, False)} · {left} · {when}"

    def q_line(q: Quotation, lang: str) -> str:
        until = ("valid until " if lang == "en" else "صالح حتى ") + iso(q.valid_until.isoformat(), lang)
        return f"{iso(q.code, lang)} · {iso(q.customer_name, lang, False)} · {iso(amount(q.total, q.currency), lang)} · {until}"

    titles = {
        "en": ("Overdue invoices ({n}, {total} left):", "Due in the next {d} day(s) ({n}):", "Quotations expiring in {d} day(s) ({n}) — follow up:",
               "Quotations that expired yesterday ({n}) — follow up, copy with new dates, or cancel:"),
        "ar": ("فواتير متأخرة ({n}، الباقي {total}):", "فواتير مستحقة خلال {d} يوم ({n}):", "عروض هتنتهي خلال {d} يوم ({n}) — تابع العميل:",
               "عروض انتهت امبارح ({n}) — تابع، أو اعمل نسخة بتواريخ جديدة، أو الغيها:"),
    }
    reports: dict[str, str] = {}
    for lang in ("en", "ar"):
        t = titles[lang]
        parts = []
        if overdue:
            parts.append(_section(t[0].format(n=len(overdue), total=iso(_sums([(i.currency, i.total - i.amount_paid) for i in overdue]), lang)),
                                  [inv_line(i, lang) for i in overdue]))
        if due_soon:
            parts.append(_section(t[1].format(d=step.due_days, n=len(due_soon)), [inv_line(i, lang) for i in due_soon]))
        if expiring:
            parts.append(_section(t[2].format(d=step.due_days, n=len(expiring)), [q_line(q, lang) for q in expiring]))
        if expired:
            parts.append(_section(t[3].format(n=len(expired)), [q_line(q, lang) for q in expired]))
        reports[lang] = "\n\n".join(parts)
    count = len(overdue) + len(due_soon) + len(expiring) + len(expired)
    return {
        "attention": count > 0, "items_count": count,
        "overdue_count": len(overdue), "overdue_total": _sums([(i.currency, i.total - i.amount_paid) for i in overdue]),
        "due_soon_count": len(due_soon), "expiring_count": len(expiring), "expired_count": len(expired),
        "overdue": [i.code for i in overdue], "due_soon": [i.code for i in due_soon],
        "expiring": [q.code for q in expiring], "expired": [q.code for q in expired],
        "report_en": reports["en"], "report_ar": reports["ar"],
    }


def monthly_invoices(db: Session, settings: Settings, owner: User | None) -> dict[str, Any]:
    _require(db, owner, "invoices.manage")
    today = datetime.now(settings.company_tz).date()
    this_month = today.replace(day=1)
    last_month = (this_month - timedelta(days=1)).replace(day=1)
    sources = db.scalars(select(Invoice).where(Invoice.status == "issued", Invoice.issue_date >= last_month,
                                               Invoice.issue_date < this_month).order_by(Invoice.number)).all()
    plans = [s for s in sources if s.items and all(x.pricing == "monthly" for x in s.items)]
    created: list[Invoice] = []
    skipped = 0
    for src in plans:
        if db.scalar(select(Invoice.id).where(Invoice.repeats_invoice_id == src.id).limit(1)) is not None:
            skipped += 1  # this plan was already copied (even if that copy was cancelled)
            continue
        inv = Invoice(title=src.title, status="draft", client_id=src.client_id, lead_id=src.lead_id, customer_name=src.customer_name,
                      customer_contact=src.customer_contact, customer_email=src.customer_email, customer_phone=src.customer_phone,
                      currency=src.currency, language=src.language, issue_date=today, due_date=today + (src.due_date - src.issue_date),
                      discount_type=src.discount_type, discount_value=src.discount_value, tax_rate=src.tax_rate, tax_label=src.tax_label,
                      subtotal=src.subtotal, discount_amount=src.discount_amount, tax_amount=src.tax_amount, total=src.total,
                      amount_paid=Decimal("0"), notes=src.notes, terms=src.terms, repeats_invoice_id=src.id, created_by_user_id=owner.id)
        for x in src.items:
            inv.items.append(InvoiceItem(position=x.position, service_id=x.service_id, service_code=x.service_code, name=x.name,
                                         description=x.description, pricing=x.pricing, quantity=x.quantity, unit_price=x.unit_price,
                                         line_total=x.line_total))
        db.add(inv)
        db.flush()
        db.refresh(inv)
        audit.record(db, "invoice.created", actor_type="system", actor_label="workflow: monthly invoices", entity_type="invoice",
                     entity_id=inv.id, details={"code": inv.code, "repeats": src.code, "customer": inv.customer_name,
                                                "total": str(inv.total), "currency": inv.currency, "status": "draft"})
        created.append(inv)
    db.flush()
    lines = [f"{i.code} · {i.customer_name} · {amount(i.total, i.currency)}" for i in created]
    return {"created_count": len(created), "created": lines, "created_codes": [i.code for i in created], "skipped_count": skipped,
            "plans_count": len(plans), "month": this_month.strftime("%Y-%m"),
            "total": _sums([(i.currency, i.total) for i in created])}
