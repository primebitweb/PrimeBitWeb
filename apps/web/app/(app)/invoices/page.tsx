"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { InvoiceStatusBadge } from "@/components/invoices/invoice-detail";
import { formatDay } from "@/components/quotations/quotation-document";
import { Guard } from "@/components/shell/app-shell";
import { ErrorBox, PageHeader, Skeleton, inputClass, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { type InvoiceFilter, listInvoices } from "@/lib/api";
import { formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const FILTERS: InvoiceFilter[] = ["open", "overdue", "unpaid", "partial", "paid", "draft", "cancelled"];

function InvoicesPage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const errorMessage = useErrorMessage();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<InvoiceFilter | "">("");
  const load = useCallback(() => listInvoices({ q: q.trim() || undefined, status: status || undefined, limit: 200 }), [q, status]);
  const { state, reload } = useApi(load);
  const sums = (m: Record<string, string>) =>
    Object.keys(m).length === 0 ? formatMoney(lang, 0, "EGP") : Object.entries(m).map(([c, v]) => formatMoney(lang, v, c)).join(" + ");

  return (
    <>
      <PageHeader
        title={t("navInvoices")}
        subtitle={t("iSubtitle")}
        action={
          session.can("invoices.manage") && (
            <Link href="/invoices/new" className="inline-flex h-9 items-center rounded-md bg-primary px-3 text-sm font-semibold text-primary-fg hover:bg-mint hover:text-navy" data-testid="invoice-new">
              {t("iNew")}
            </Link>
          )
        }
      />
      {state.kind === "ready" && (
        <div className="mb-4 grid gap-3 sm:grid-cols-2" data-testid="invoices-owed">
          <div className="border border-border bg-surface p-4">
            <p className="text-xs text-muted">{t("iOwed")}</p>
            <p className="mt-1 text-xl font-bold tabular-nums"><bdi dir="ltr">{sums(state.data.owed)}</bdi></p>
          </div>
          <div className="border border-border bg-surface p-4">
            <p className="text-xs text-muted">{t("iOverdueTotal")}</p>
            <p className={`mt-1 text-xl font-bold tabular-nums ${Object.keys(state.data.overdue).length ? "text-danger" : ""}`} data-testid="invoices-overdue">
              <bdi dir="ltr">{sums(state.data.overdue)}</bdi>
            </p>
          </div>
        </div>
      )}
      <div className="mb-4 flex flex-wrap gap-2">
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("qSearch")} aria-label={t("qSearch")} className={`${inputClass} !w-64`} data-testid="invoice-search" />
        <select value={status} onChange={(e) => setStatus(e.target.value as InvoiceFilter | "")} aria-label={t("qStatus")} className={`${inputClass} !w-48`} data-testid="invoice-status-filter">
          <option value="">{t("qAll")}</option>
          {FILTERS.map((f) => <option key={f} value={f}>{td(`if_${f}`, f)}</option>)}
        </select>
      </div>
      {state.kind === "loading" && <Skeleton className="h-48 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && state.data.items.length === 0 && (
        <p className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted" data-testid="invoices-empty">
          {q || status ? t("iNoMatch") : t("iEmpty")}
        </p>
      )}
      {state.kind === "ready" && state.data.items.length > 0 && (
        <div className="overflow-x-auto border border-border">
          <table className="w-full min-w-[760px] text-sm" data-testid="invoices-list">
            <thead className="bg-surface-2 text-xs text-muted">
              <tr>
                <th className="p-3 text-start font-semibold">{t("iColInvoice")}</th>
                <th className="p-3 text-start font-semibold">{t("qCustomer")}</th>
                <th className="p-3 text-end font-semibold">{t("iTotal")}</th>
                <th className="p-3 text-end font-semibold">{t("iBalance")}</th>
                <th className="p-3 text-start font-semibold">{t("qStatus")}</th>
                <th className="p-3 text-start font-semibold">{t("iDueDate")}</th>
              </tr>
            </thead>
            <tbody>
              {state.data.items.map((x) => (
                <tr key={x.id} className="border-t border-border" data-testid="invoice-row">
                  <td className="p-3">
                    <Link href={`/invoices/${x.id}`} className="font-semibold hover:underline"><bdi dir="auto">{x.title}</bdi></Link>
                    <bdi className="block font-mono text-xs text-muted">{x.code}</bdi>
                  </td>
                  <td className="p-3"><bdi>{x.customer.name}</bdi></td>
                  <td className="p-3 text-end tabular-nums"><bdi dir="ltr">{formatMoney(lang, x.total, x.currency)}</bdi></td>
                  <td className="p-3 text-end font-semibold tabular-nums">
                    {x.status === "issued" ? <bdi dir="ltr">{formatMoney(lang, x.balance, x.currency)}</bdi> : <span className="text-muted">—</span>}
                  </td>
                  <td className="p-3"><InvoiceStatusBadge i={x} /></td>
                  <td className="p-3 text-xs text-muted">{formatDay(lang, x.due_date)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <InvoicesPage />
    </Guard>
  );
}
