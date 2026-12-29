"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { StatusBadge } from "@/components/quotations/quotation-detail";
import { formatDay, withAmount } from "@/components/quotations/quotation-document";
import { Guard } from "@/components/shell/app-shell";
import { ErrorBox, PageHeader, Skeleton, inputClass, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { listQuotations, QUOTATION_STATUSES, type QuotationQuery } from "@/lib/api";
import { formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

type Filter = NonNullable<QuotationQuery["status"]> | "";

function QuotationsPage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const errorMessage = useErrorMessage();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<Filter>("");
  const load = useCallback(() => listQuotations({ q: q.trim() || undefined, status: status || undefined, limit: 200 }), [q, status]);
  const { state, reload } = useApi(load);

  return (
    <>
      <PageHeader
        title={t("navQuotations")}
        subtitle={t("qSubtitle")}
        action={
          session.can("quotations.manage") && (
            <Link href="/quotations/new" className="inline-flex h-9 items-center rounded-md bg-primary px-3 text-sm font-semibold text-primary-fg hover:bg-mint hover:text-navy" data-testid="quotation-new">
              {t("qNew")}
            </Link>
          )
        }
      />
      <div className="mb-4 flex flex-wrap gap-2">
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("qSearch")} aria-label={t("qSearch")} className={`${inputClass} !w-64`} data-testid="quotation-search" />
        <select value={status} onChange={(e) => setStatus(e.target.value as Filter)} aria-label={t("qStatus")} className={`${inputClass} !w-48`} data-testid="quotation-status-filter">
          <option value="">{t("qAll")}</option>
          <option value="open">{t("qOpen")}</option>
          {QUOTATION_STATUSES.map((s) => (
            <option key={s} value={s}>
              {td(`qst_${s}`, s)}
            </option>
          ))}
          <option value="expired">{t("qExpired")}</option>
        </select>
      </div>
      {state.kind === "loading" && <Skeleton className="h-48 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && state.data.items.length === 0 && (
        <p className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted" data-testid="quotations-empty">
          {q || status ? t("qNoMatch") : t("qEmpty")}
        </p>
      )}
      {state.kind === "ready" && state.data.items.length > 0 && (
        <div className="overflow-x-auto border border-border">
          <table className="w-full min-w-[720px] text-sm" data-testid="quotations-list">
            <thead className="bg-surface-2 text-xs text-muted">
              <tr>
                <th className="p-3 text-start font-semibold">{t("qColQuotation")}</th>
                <th className="p-3 text-start font-semibold">{t("qCustomer")}</th>
                <th className="p-3 text-end font-semibold">{t("qTotal")}</th>
                <th className="p-3 text-start font-semibold">{t("qStatus")}</th>
                <th className="p-3 text-start font-semibold">{t("qValidUntil")}</th>
              </tr>
            </thead>
            <tbody>
              {state.data.items.map((x) => (
                <tr key={x.id} className="border-t border-border" data-testid="quotation-row">
                  <td className="p-3">
                    <Link href={`/quotations/${x.id}`} className="font-semibold hover:underline">
                      <bdi dir="auto">{x.title}</bdi>
                    </Link>
                    <bdi className="block font-mono text-xs text-muted">{x.code}</bdi>
                  </td>
                  <td className="p-3">
                    <bdi>{x.customer.name}</bdi>
                    {x.customer.kind && <span className="block text-xs text-muted">{t(x.customer.kind === "lead" ? "qKindLead" : "qKindClient")}</span>}
                  </td>
                  <td className="p-3 text-end tabular-nums">
                    <bdi dir="ltr" className="font-semibold">{formatMoney(lang, x.total, x.currency)}</bdi>
                    {Number(x.recurring_monthly) > 0 && (
                      <span className="block text-xs text-muted">{withAmount(t("qThenMonthly"), formatMoney(lang, x.recurring_monthly, x.currency))}</span>
                    )}
                  </td>
                  <td className="p-3"><StatusBadge q={x} /></td>
                  <td className="p-3 text-xs text-muted">{formatDay(lang, x.valid_until)}</td>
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
      <QuotationsPage />
    </Guard>
  );
}
