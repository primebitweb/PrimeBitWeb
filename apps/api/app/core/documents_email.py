"""Phase 11.3: a quotation or an invoice as an email to the client.

The document is written into the email itself (HTML with inline styles, right-to-left for Arabic, plus a plain-text
version), in the document's own language, under a short personal message the CEO can edit. Nothing here sends:
the API sends only after the CEO confirms in the send dialog.
"""

from __future__ import annotations

import html
from datetime import date
from decimal import Decimal
from typing import Any

from app.core.config import Settings
from app.models import Invoice, Quotation

L = {
    "en": dict(quotation="Quotation", invoice="Invoice", no="No.", date="Date", valid="Valid until", due="Due date", to="Prepared for",
               item="Item", qty="Qty", unit="Unit price", amount="Amount", subtotal="Subtotal", discount="Discount", tax="Tax",
               total="Total", paid="Paid", balance="Balance due", then_m="Then {a} per month", then_y="then {a} per year",
               before_tax="(before tax)", notes="Notes", terms="Terms", how="How to pay", per_month="per month", per_year="per year",
               per_hour="per hour", from_="from"),
    "ar": dict(quotation="عرض سعر", invoice="فاتورة", no="رقم", date="التاريخ", valid="صالح حتى", due="تاريخ الاستحقاق", to="مقدم إلى",
               item="البند", qty="الكمية", unit="سعر الوحدة", amount="المبلغ", subtotal="المجموع", discount="الخصم", tax="الضريبة",
               total="الإجمالي", paid="المدفوع", balance="المتبقي", then_m="ثم {a} شهريًا", then_y="ثم {a} سنويًا",
               before_tax="(قبل الضريبة)", notes="ملاحظات", terms="الشروط", how="طريقة الدفع", per_month="شهريًا", per_year="سنويًا",
               per_hour="للساعة", from_="يبدأ من"),
}
MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def money(v: Decimal, currency: str) -> str:
    s = f"{Decimal(v).quantize(Decimal('0.01')):,.2f}"
    return f"{s[:-3] if s.endswith('.00') else s} {currency}"


def day(lang: str, d: date) -> str:
    return f"{d.day} {(MONTHS_AR if lang == 'ar' else MONTHS_EN)[d.month - 1]} {d.year}"


def _isinvoice(doc: Quotation | Invoice) -> bool:
    return isinstance(doc, Invoice)


def default_subject(doc: Quotation | Invoice, settings: Settings) -> str:
    company = settings.company_name
    if _isinvoice(doc):
        return f"فاتورة {doc.code} — {company}" if doc.language == "ar" else f"Invoice {doc.code} — {company}"
    return (f"عرض سعر {doc.code}: {doc.title} — {company}" if doc.language == "ar" else f"Quotation {doc.code}: {doc.title} — {company}")[:200]


def default_message(doc: Quotation | Invoice, sender_name: str, settings: Settings) -> str:
    who = doc.customer_contact or doc.customer_name
    ar = doc.language == "ar"
    if _isinvoice(doc):
        left = money(doc.total - doc.amount_paid, doc.currency)
        if ar:
            body = (f"أهلًا {who}،\n\nتلاقي تحت الفاتورة {doc.code}: {doc.title}، والمبلغ المستحق {left} حتى {day('ar', doc.due_date)}.\n"
                    + ("طريقة الدفع مكتوبة في آخر الفاتورة.\n" if settings.company_payment_info else "")
                    + "شكرًا لتعاملك معانا، ولو عندك أي سؤال رد على الإيميل ده.")
        else:
            body = (f"Hello {who},\n\nBelow is invoice {doc.code}: {doc.title}, with {left} due by {day('en', doc.due_date)}.\n"
                    + ("How to pay is at the end of the invoice.\n" if settings.company_payment_info else "")
                    + "Thank you for working with us. If you have any question, just reply to this email.")
    else:
        if ar:
            body = (f"أهلًا {who}،\n\nشكرًا لاهتمامك. تلاقي تحت عرض السعر {doc.code}: {doc.title}، وهو صالح حتى {day('ar', doc.valid_until)}.\n"
                    "لو عندك أي سؤال أو حابب نعدّل حاجة، رد على الإيميل ده.")
        else:
            body = (f"Hello {who},\n\nThank you for your interest. Below is quotation {doc.code}: {doc.title}, valid until "
                    f"{day('en', doc.valid_until)}.\nIf you have any question or would like a change, just reply to this email.")
    sign = "مع خالص التحية،" if ar else "Best regards,"
    return f"{body}\n\n{sign}\n{sender_name}\n{settings.company_name}"


def render(doc: Quotation | Invoice, message: str, settings: Settings) -> tuple[str, str]:
    """(text, html) of the email: the personal message, then the document."""
    lang = doc.language if doc.language in L else "en"
    t = L[lang]
    rtl = lang == "ar"
    e = html.escape
    side, other = ("right", "left") if rtl else ("left", "right")
    inv = doc if _isinvoice(doc) else None
    m = lambda v: f'<span dir="ltr" style="unicode-bidi:isolate">{e(money(v, doc.currency))}</span>'  # noqa: E731
    per = {"monthly": t["per_month"], "yearly": t["per_year"], "hourly": t["per_hour"]}

    rows = []
    for i in doc.items:
        desc = f'<div style="color:#4f5666;font-size:12px;margin-top:2px">{e(i.description)}</div>' if i.description else ""
        unit = (f'<span style="color:#4f5666;font-size:11px">{e(t["from_"])} </span>' if i.pricing == "starting_from" else "") + m(i.unit_price)
        if i.pricing in per:
            unit += f'<div style="color:#4f5666;font-size:11px">{e(per[i.pricing])}</div>'
        rows.append(f'<tr><td style="padding:8px 0;border-bottom:1px solid #e5e7eb;text-align:{side}"><b>{e(i.name)}</b>{desc}</td>'
                    f'<td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:center">{Decimal(i.quantity).normalize():f}</td>'
                    f'<td style="padding:8px 0;border-bottom:1px solid #e5e7eb;text-align:{other};white-space:nowrap">{unit}</td>'
                    f'<td style="padding:8px 0;border-bottom:1px solid #e5e7eb;text-align:{other};white-space:nowrap"><b>{m(i.line_total)}</b></td></tr>')

    totals: list[tuple[str, str, Decimal, bool]] = []   # label, sign, amount, bold
    if doc.discount_amount > 0 or doc.tax_amount > 0:
        totals.append((t["subtotal"], "", doc.subtotal, False))
    if doc.discount_amount > 0:
        pct = f" ({Decimal(doc.discount_value).normalize():f}%)" if doc.discount_type == "percent" else ""
        totals.append((t["discount"] + pct, "− ", doc.discount_amount, False))
    if doc.tax_amount > 0:
        totals.append(((doc.tax_label or t["tax"]) + f" ({Decimal(doc.tax_rate).normalize():f}%)", "", doc.tax_amount, False))
    totals.append((t["total"], "", doc.total, True))
    if inv is not None and inv.amount_paid > 0:
        totals.append((t["paid"], "− ", inv.amount_paid, False))
        totals.append((t["balance"], "", inv.total - inv.amount_paid, True))
    tot_html = "".join(f'<tr><td style="padding:4px 0;text-align:{side};{"font-weight:bold;font-size:15px" if b else "color:#4f5666"}">{e(k)}</td>'
                       f'<td style="padding:4px 0 4px 16px;text-align:{other};{"font-weight:bold;font-size:15px" if b else ""}">{sign}{m(v)}</td></tr>'
                       for k, sign, v, b in totals)

    extra = []
    recurring = ""
    if inv is None:
        parts = []
        if doc.recurring_monthly > 0:
            parts.append(e(t["then_m"]).replace("{a}", m(doc.recurring_monthly)))
        if doc.recurring_yearly > 0:
            parts.append(e(t["then_y"]).replace("{a}", m(doc.recurring_yearly)))
        if parts:
            recurring = (f'<p style="margin:6px 0 0;text-align:{other};color:#4f5666;font-size:12px">{" · ".join(parts)}'
                         f'{(" " + e(t["before_tax"])) if doc.tax_amount > 0 else ""}</p>')
    for title, text in ((t["notes"], doc.notes), (t["how"], settings.company_payment_info if inv is not None else None), (t["terms"], doc.terms)):
        if text:
            extra.append(f'<p style="margin:18px 0 4px;font-size:11px;font-weight:bold;color:#4f5666;text-transform:uppercase">{e(title)}</p>'
                         f'<p style="margin:0;white-space:pre-line">{e(text)}</p>')

    c = settings
    contact_bits = " · ".join(e(x) for x in (c.company_website.replace("https://", "").replace("http://", "") if c.company_website else "",
                                              c.company_email, c.company_phone) if x)
    second = (t["due"], day(lang, inv.due_date)) if inv is not None else (t["valid"], day(lang, doc.valid_until))
    msg_html = "".join(f'<p style="margin:0 0 8px">{e(line) or "&nbsp;"}</p>' for line in message.split("\n"))
    who = " · ".join(e(x) for x in (doc.customer_contact, doc.customer_email, doc.customer_phone) if x)
    body = f"""<!doctype html><html lang="{lang}" dir="{'rtl' if rtl else 'ltr'}"><body style="margin:0;background:#f1f3f1;font-family:Tahoma,Arial,sans-serif;color:#010f2a;font-size:14px">
<div style="max-width:680px;margin:0 auto;padding:20px">
<div style="text-align:{side};margin-bottom:16px">{msg_html}</div>
<div style="background:#ffffff;border:1px solid #dde1dd;padding:24px;text-align:{side}">
<table role="presentation" width="100%" style="border-collapse:collapse;border-bottom:2px solid #010f2a"><tr>
<td style="padding-bottom:14px;text-align:{side};vertical-align:top"><div style="font-size:20px;font-weight:bold">{e(c.company_name)}</div>
<div style="color:#4f5666;font-size:12px;margin-top:4px">{contact_bits}{('<br>' + e(c.company_address)) if c.company_address else ''}</div></td>
<td style="padding-bottom:14px;text-align:{other};vertical-align:top"><div style="font-size:18px;font-weight:bold;color:#4f5666">{e(t['invoice'] if inv is not None else t['quotation'])}</div>
<div style="font-size:12px;margin-top:4px">{e(t['no'])}: <b dir="ltr">{e(doc.code)}</b><br>{e(t['date'])}: {e(day(lang, doc.issue_date))}<br>{e(second[0])}: {e(second[1])}</div></td>
</tr></table>
<p style="margin:16px 0 2px;font-size:11px;font-weight:bold;color:#4f5666">{e(t['to'])}</p>
<p style="margin:0;font-weight:bold;font-size:15px">{e(doc.customer_name)}</p>
{f'<p style="margin:2px 0 0;color:#4f5666;font-size:12px">{who}</p>' if who else ''}
<p style="margin:14px 0 8px;font-weight:bold;font-size:16px">{e(doc.title)}</p>
<table role="presentation" width="100%" style="border-collapse:collapse;font-size:13px">
<tr style="color:#4f5666;font-size:11px"><th style="padding:6px 0;text-align:{side};border-bottom:1px solid #cbd0cb">{e(t['item'])}</th>
<th style="padding:6px 8px;border-bottom:1px solid #cbd0cb">{e(t['qty'])}</th>
<th style="padding:6px 0;text-align:{other};border-bottom:1px solid #cbd0cb">{e(t['unit'])}</th>
<th style="padding:6px 0;text-align:{other};border-bottom:1px solid #cbd0cb">{e(t['amount'])}</th></tr>
{''.join(rows)}
</table>
<table role="presentation" style="border-collapse:collapse;margin-top:12px;margin-{side}:auto">{tot_html}</table>
{recurring}
{''.join(extra)}
</div></div></body></html>"""

    # plain text, for mail apps that don't show HTML
    lines = [message, "", "—" * 20, f"{t['invoice'] if inv is not None else t['quotation']} {doc.code} · {doc.title}",
             f"{t['date']}: {day(lang, doc.issue_date)} · {second[0]}: {second[1]}", f"{t['to']}: {doc.customer_name}", ""]
    for i in doc.items:
        lines.append(f"• {i.name} — {Decimal(i.quantity).normalize():f} × {money(i.unit_price, doc.currency)} = {money(i.line_total, doc.currency)}")
    lines.append("")
    for k, sign, v, _ in totals:
        lines.append(f"{k}: {sign}{money(v, doc.currency)}")
    for title, text in ((t["notes"], doc.notes), (t["how"], settings.company_payment_info if inv is not None else None), (t["terms"], doc.terms)):
        if text:
            lines += ["", f"{title}:", text]
    lines += ["", f"{c.company_name}" + (f" · {c.company_website}" if c.company_website else "")]
    return "\n".join(lines), body


def history(db: Any, entity_type: str, entity_id: Any) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from app.models import EmailMessage

    rows = db.scalars(select(EmailMessage).where(EmailMessage.entity_type == entity_type, EmailMessage.entity_id == entity_id)
                      .order_by(EmailMessage.created_at.desc()).limit(20)).all()
    return [{"to": r.to_address, "cc": r.cc, "status": r.status, "error_code": r.error_code, "sent_at": r.sent_at, "created_at": r.created_at}
            for r in rows]
