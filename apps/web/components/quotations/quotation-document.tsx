"use client";

import type { InvoiceDetail, QuotationDetail } from "@/lib/api";
import { formatMoney, translate, type MessageKey } from "@/lib/i18n";

/** "2026-12-29" → "29 December 2026" / "29 ديسمبر 2026" without time-zone shifts. */
export function formatDay(lang: "ar" | "en", iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB", { day: "numeric", month: "long", year: "numeric" }).format(new Date(y, m - 1, d));
}

/** A sentence with "{amount}" in it, the amount kept left-to-right inside Arabic text. */
export function withAmount(template: string, amount: string) {
  const [before, after = ""] = template.split("{amount}");
  return (
    <>
      {before}
      <bdi dir="ltr">{amount}</bdi>
      {after}
    </>
  );
}

const PER: Record<string, MessageKey | null> = { monthly: "qdPerMonth", yearly: "qdPerYear", hourly: "qdPerHour", fixed: null, starting_from: null };

/** The quotation as the client sees it, in the quotation's own language (not the screen's). Printed as is. */
export function QuotationDocument({ q }: { q: QuotationDetail }) {
  return <CommercialDocument d={q} />;
}

/** A quotation or an invoice (Phase 10.3), in its own language: same layout, the invoice adds what was paid. */
export function CommercialDocument({ d: q }: { d: QuotationDetail | InvoiceDetail }) {
  const invoice = "due_date" in q ? q : null;
  const lang = q.language;
  const tr = (key: MessageKey, vars?: Record<string, string | number>) => translate(lang, key, vars);
  const money = (v: string) => formatMoney(lang, v, q.currency);
  const hasTax = Number(q.tax_rate) > 0;
  const hasDiscount = Number(q.discount_amount) > 0;
  const c = q.company;
  const who = q.customer;
  return (
    <article
      dir={lang === "ar" ? "rtl" : "ltr"}
      lang={lang}
      data-print-root
      data-testid={invoice ? "invoice-document" : "quotation-document"}
      className="mx-auto w-full max-w-[820px] bg-white p-4 text-[13px] leading-relaxed text-neutral-900 shadow-sm sm:p-10 print:max-w-none print:p-0 print:shadow-none"
    >
      <header className="flex flex-wrap items-start justify-between gap-6 border-b-2 border-neutral-900 pb-5">
        <div className="min-w-0">
          <p className="text-2xl font-extrabold tracking-tight">{c.name}</p>
          <div className="mt-1 grid gap-0.5 text-xs text-neutral-600">
            {c.website && <bdi dir="ltr">{c.website.replace(/^https?:\/\//, "")}</bdi>}
            {c.email && <bdi dir="ltr">{c.email}</bdi>}
            {c.phone && <bdi dir="ltr">{c.phone}</bdi>}
            {c.address && <span>{c.address}</span>}
          </div>
        </div>
        <div className="text-end">
          <p className="text-xl font-bold uppercase tracking-wide text-neutral-700">{tr(invoice ? "idInvoice" : "qdQuotation")}</p>
          {invoice?.status === "cancelled" && <p className="mt-1 inline-block border-2 border-red-700 px-2 text-sm font-bold uppercase text-red-700" data-testid="id-stamp">{tr("idStampCancelled")}</p>}
          {invoice?.payment_state === "paid" && <p className="mt-1 inline-block border-2 border-emerald-700 px-2 text-sm font-bold uppercase text-emerald-700" data-testid="id-stamp">{tr("idStampPaid")}</p>}
          <dl className="mt-1 grid grid-cols-[auto_auto] justify-end gap-x-3 text-xs">
            <dt className="text-neutral-500">{tr("qdNo")}</dt>
            <dd className="font-mono font-semibold"><bdi dir="ltr">{q.code}</bdi></dd>
            <dt className="text-neutral-500">{tr("qdIssued")}</dt>
            <dd>{formatDay(lang, q.issue_date)}</dd>
            <dt className="text-neutral-500">{tr(invoice ? "idDueDate" : "qdValidUntil")}</dt>
            <dd>{formatDay(lang, invoice ? invoice.due_date : (q as QuotationDetail).valid_until)}</dd>
          </dl>
        </div>
      </header>

      <section className="mt-5 grid gap-1">
        <p className="text-xs font-semibold uppercase tracking-wide text-neutral-500">{tr("qdTo")}</p>
        <p className="text-base font-bold"><bdi>{who.name}</bdi></p>
        <p className="flex flex-wrap gap-x-4 text-xs text-neutral-600">
          {who.contact && <bdi>{who.contact}</bdi>}
          {who.email && <bdi dir="ltr">{who.email}</bdi>}
          {who.phone && <bdi dir="ltr">{who.phone}</bdi>}
        </p>
        <p className="mt-3 text-lg font-bold" data-testid="qd-title"><bdi>{q.title}</bdi></p>
      </section>

      <table className="mt-4 w-full border-collapse text-start">
        <thead>
          <tr className="border-b border-neutral-300 text-xs text-neutral-500">
            <th className="py-2 text-start font-semibold">{tr("qdItem")}</th>
            <th className="w-12 py-2 text-center font-semibold sm:w-16">{tr("qdQty")}</th>
            <th className="hidden w-32 py-2 text-end font-semibold sm:table-cell print:table-cell">{tr("qdUnit")}</th>
            <th className="w-24 py-2 text-end font-semibold sm:w-32">{tr("qdLineTotal")}</th>
          </tr>
        </thead>
        <tbody>
          {q.items.map((i) => {
            const per = PER[i.pricing];
            return (
              <tr key={i.id} className="break-inside-avoid border-b border-neutral-200 align-top" data-testid="qd-line">
                <td className="py-2.5 pe-3">
                  <p className="font-semibold"><bdi>{i.name}</bdi></p>
                  {i.description && <p className="mt-0.5 whitespace-pre-line text-xs text-neutral-600" dir="auto">{i.description}</p>}
                </td>
                <td className="py-2.5 text-center tabular-nums">{Number(i.quantity)}</td>
                <td className="hidden py-2.5 text-end tabular-nums sm:table-cell print:table-cell">
                  {i.pricing === "starting_from" && <span className="text-xs text-neutral-500">{tr("qdStartingFrom")} </span>}
                  <bdi dir="ltr">{money(i.unit_price)}</bdi>
                  {per && <span className="block text-[11px] text-neutral-500">{tr(per)}</span>}
                </td>
                <td className="py-2.5 text-end font-semibold tabular-nums"><bdi dir="ltr">{money(i.line_total)}</bdi></td>
              </tr>
            );
          })}
        </tbody>
      </table>

      <div className="mt-4 flex justify-end">
        <dl className="grid w-full max-w-xs grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 text-sm" data-testid="qd-totals">
          {(hasDiscount || hasTax) && (
            <>
              <dt className="text-neutral-600">{tr("qdSubtotal")}</dt>
              <dd className="text-end tabular-nums"><bdi dir="ltr">{money(q.subtotal)}</bdi></dd>
            </>
          )}
          {hasDiscount && (
            <>
              <dt className="text-neutral-600">
                {tr("qdDiscount")}
                {q.discount_type === "percent" && <> ({Number(q.discount_value)}%)</>}
              </dt>
              <dd className="text-end tabular-nums"><bdi dir="ltr">− {money(q.discount_amount)}</bdi></dd>
            </>
          )}
          {hasTax && (
            <>
              <dt className="text-neutral-600">
                {q.tax_label || tr("qdTax")} ({Number(q.tax_rate)}%)
              </dt>
              <dd className="text-end tabular-nums"><bdi dir="ltr">{money(q.tax_amount)}</bdi></dd>
            </>
          )}
          <dt className="border-t-2 border-neutral-900 pt-2 text-base font-bold">{tr("qdTotal")}</dt>
          <dd className="border-t-2 border-neutral-900 pt-2 text-end text-base font-extrabold tabular-nums" data-testid="qd-total">
            <bdi dir="ltr">{money(q.total)}</bdi>
          </dd>
        </dl>
      </div>
      {invoice && Number(invoice.amount_paid) > 0 && (
        <div className="mt-2 flex justify-end">
          <dl className="grid w-full max-w-xs grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 text-sm" data-testid="id-paid">
            <dt className="text-neutral-600">{tr("idPaid")}</dt>
            <dd className="text-end tabular-nums"><bdi dir="ltr">− {money(invoice.amount_paid)}</bdi></dd>
            <dt className="font-bold">{tr("idBalance")}</dt>
            <dd className="text-end font-bold tabular-nums" data-testid="id-balance"><bdi dir="ltr">{money(invoice.balance)}</bdi></dd>
          </dl>
        </div>
      )}
      {!invoice && (Number((q as QuotationDetail).recurring_monthly) > 0 || Number((q as QuotationDetail).recurring_yearly) > 0) && (
        <p className="mt-2 text-end text-xs text-neutral-600" data-testid="qd-recurring">
          {Number((q as QuotationDetail).recurring_monthly) > 0 && withAmount(tr("qdThenMonthly"), money((q as QuotationDetail).recurring_monthly))}
          {Number((q as QuotationDetail).recurring_monthly) > 0 && Number((q as QuotationDetail).recurring_yearly) > 0 && " · "}
          {Number((q as QuotationDetail).recurring_yearly) > 0 && withAmount(tr("qdThenYearly"), money((q as QuotationDetail).recurring_yearly))}
          {hasTax && ` ${tr("qdBeforeTax")}`}
        </p>
      )}

      {q.notes && (
        <section className="mt-6 break-inside-avoid">
          <p className="text-xs font-semibold uppercase tracking-wide text-neutral-500">{tr("qdNotes")}</p>
          <p className="mt-1 whitespace-pre-line" dir="auto">{q.notes}</p>
        </section>
      )}
      {invoice?.payment_info && invoice.status !== "cancelled" && (
        <section className="mt-6 break-inside-avoid">
          <p className="text-xs font-semibold uppercase tracking-wide text-neutral-500">{tr("idHowToPay")}</p>
          <p className="mt-1 whitespace-pre-line" dir="auto" data-testid="id-payment-info">{invoice.payment_info}</p>
        </section>
      )}
      {q.terms && (
        <section className="mt-6 break-inside-avoid border-t border-neutral-200 pt-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-neutral-500">{tr("qdTerms")}</p>
          <p className="mt-1 whitespace-pre-line text-xs text-neutral-700" dir="auto">{q.terms}</p>
        </section>
      )}
    </article>
  );
}
