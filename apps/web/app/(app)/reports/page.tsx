"use client";

import Link from "next/link";
import { useCallback, useMemo, useState } from "react";
import { formatDay } from "@/components/quotations/quotation-document";
import { Guard } from "@/components/shell/app-shell";
import { Button, Card, ErrorBox, inputClass, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { type FinanceReport, getFinanceReport } from "@/lib/api";
import { formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

type Preset = "month" | "3m" | "year" | "12m" | "custom";
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function presetRange(p: Preset): { from?: string; to?: string } {
  const now = new Date();
  if (p === "month") return { from: iso(new Date(now.getFullYear(), now.getMonth(), 1)) };
  if (p === "3m") return { from: iso(new Date(now.getFullYear(), now.getMonth() - 2, 1)) };
  if (p === "year") return { from: iso(new Date(now.getFullYear(), 0, 1)) };
  return {}; // 12m: the server's default
}

function monthLabel(lang: "ar" | "en", ym: string) {
  const [y, m] = ym.split("-").map(Number);
  return new Intl.DateTimeFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB", { month: "short", year: "2-digit" }).format(new Date(y, m - 1, 1));
}

/** Collected per month, one currency: thin bars on a shared baseline, hover for the exact amount, a table for screen readers. */
function MonthlyBars({ rep, currency }: { rep: FinanceReport; currency: string }) {
  const { t, lang } = usePrefs();
  const [hover, setHover] = useState<string | null>(null);
  const data = rep.months.map((m) => ({ m, v: Number(rep.collected_by_month[currency]?.[m] ?? 0), inv: Number(rep.invoiced_by_month[currency]?.[m] ?? 0) }));
  const max = Math.max(...data.map((d) => d.v), 1);
  const money = (v: number) => formatMoney(lang, v, currency);
  return (
    <figure className="grid min-w-0 grid-cols-1 gap-2" data-testid="r-chart">
      <div className="relative flex h-48 items-end gap-[2px] border-b border-border" role="img" aria-label={t("rChartLabel", { currency })}>
        {data.map((d) => (
          <div
            key={d.m}
            className="group relative flex h-full min-w-0 flex-1 items-end"
            onMouseEnter={() => setHover(d.m)}
            onMouseLeave={() => setHover(null)}
            data-testid="r-bar"
            data-month={d.m}
            data-value={d.v}
          >
            <div className="w-full rounded-t-[4px] bg-primary transition-opacity group-hover:opacity-80" style={{ height: d.v > 0 ? `${Math.max((d.v / max) * 100, 1.5)}%` : 0 }} />
            {hover === d.m && (
              <div className="pointer-events-none absolute bottom-full start-1/2 z-10 mb-1 -translate-x-1/2 whitespace-nowrap border border-border bg-surface px-2 py-1 text-xs shadow-sm rtl:translate-x-1/2" role="tooltip">
                <p className="font-semibold">{monthLabel(lang, d.m)}</p>
                <p>{t("rCollected")}: <bdi dir="ltr">{money(d.v)}</bdi></p>
                <p className="text-muted">{t("rInvoiced")}: <bdi dir="ltr">{money(d.inv)}</bdi></p>
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="flex gap-[2px] text-[10px] text-muted" aria-hidden>
        {data.map((d, i) => (
          <span key={d.m} className={`min-w-0 flex-1 truncate text-center ${data.length <= 6 || i % 3 === 0 ? "" : "max-sm:invisible"}`}>
            {data.length <= 12 || i % 2 === 0 ? monthLabel(lang, d.m) : ""}
          </span>
        ))}
      </div>
      <details className="text-xs text-muted print:hidden">
        <summary className="cursor-pointer">{t("rShowTable")}</summary>
        <table className="mt-2 w-full text-sm" data-testid="r-month-table">
          <thead><tr className="text-xs"><th className="text-start">{t("rMonth")}</th><th className="text-end">{t("rCollected")}</th><th className="text-end">{t("rInvoiced")}</th></tr></thead>
          <tbody>
            {data.map((d) => (
              <tr key={d.m} className="border-t border-border"><td>{monthLabel(lang, d.m)}</td><td className="text-end tabular-nums"><bdi dir="ltr">{money(d.v)}</bdi></td><td className="text-end tabular-nums"><bdi dir="ltr">{money(d.inv)}</bdi></td></tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

function Tile({ label, value, tone, testid }: { label: string; value: string; tone?: "danger"; testid?: string }) {
  return (
    <div className="border border-border bg-surface p-4" data-testid={testid}>
      <p className="text-xs text-muted">{label}</p>
      <p className={`mt-1 text-xl font-bold tabular-nums ${tone === "danger" ? "text-danger" : ""}`}><bdi dir="ltr">{value}</bdi></p>
    </div>
  );
}

function ReportsPage() {
  const { t, td, lang } = usePrefs();
  const errorMessage = useErrorMessage();
  const [preset, setPreset] = useState<Preset>("12m");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const invalid = preset === "custom" && Boolean(from && to && from > to);
  const range = useMemo(() => (preset === "custom" && !invalid ? { from: from || undefined, to: to || undefined } : presetRange(preset === "custom" ? "12m" : preset)), [preset, from, to, invalid]);
  const load = useCallback(() => getFinanceReport(range), [range]);
  const { state, reload } = useApi(load);
  const presets: Preset[] = ["month", "3m", "year", "12m", "custom"];

  return (
    <>
      <PageHeader title={t("navReports")} subtitle={t("rSubtitle")} action={<Button onClick={() => window.print()} data-testid="r-print">{t("qPrint")}</Button>} />
      <div className="mb-5 flex flex-wrap items-end gap-2 print:hidden" data-testid="r-period">
        {presets.map((p) => (
          <Button key={p} variant={preset === p ? "primary" : "secondary"} onClick={() => setPreset(p)} data-testid={`r-preset-${p}`}>{t(`rPreset_${p}`)}</Button>
        ))}
        {preset === "custom" && (
          <>
            <label className="grid gap-1 text-xs text-muted">{t("rFrom")}<input type="date" value={from} onChange={(e) => setFrom(e.target.value)} className={`${inputClass} !w-40`} data-testid="r-from" /></label>
            <label className="grid gap-1 text-xs text-muted">{t("rTo")}<input type="date" value={to} onChange={(e) => setTo(e.target.value)} className={`${inputClass} !w-40`} data-testid="r-to" /></label>
          </>
        )}
      </div>
      {invalid && <p role="alert" className="text-sm text-danger" data-testid="r-invalid">{t("err_period_invalid")}</p>}
      {!invalid && state.kind === "loading" && <Skeleton className="h-96 w-full" />}
      {!invalid && state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {!invalid && state.kind === "ready" && (() => {
        const rep = state.data;
        const cur = picked && rep.currencies.includes(picked) ? picked : rep.currencies[0];
        const money = (v: string | number, c = cur) => formatMoney(lang, v, c);
        const q = rep.quotations;
        return (
          <div className="print-light grid gap-5" data-print-root data-testid="r-report">
            <p className="text-sm text-muted" data-testid="r-range">
              {t("rPeriod", { from: formatDay(lang, rep.period.from), to: formatDay(lang, rep.period.to) })}
            </p>
            {rep.currencies.length === 0 ? (
              <p className="rounded-md border border-dashed border-border p-6 text-center text-sm text-muted" data-testid="r-empty">{t("rEmpty")}</p>
            ) : (
              <>
                {rep.currencies.length > 1 && (
                  <div className="flex flex-wrap gap-2 print:hidden" role="tablist" aria-label={t("qCurrency")} data-testid="r-currencies">
                    {rep.currencies.map((c) => (
                      <Button key={c} role="tab" aria-selected={c === cur} variant={c === cur ? "primary" : "secondary"} onClick={() => setPicked(c)}>{c}</Button>
                    ))}
                  </div>
                )}
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <Tile label={t("rCollected")} value={money(rep.totals[cur].collected)} testid="r-collected" />
                  <Tile label={t("rInvoiced")} value={money(rep.totals[cur].invoiced)} testid="r-invoiced" />
                  <Tile label={t("rOwed")} value={money(rep.totals[cur].owed)} testid="r-owed" />
                  <Tile label={t("rOverdue")} value={money(rep.totals[cur].overdue)} tone={Number(rep.totals[cur].overdue) > 0 ? "danger" : undefined} testid="r-overdue" />
                </div>
                <Card title={t("rByMonth", { currency: cur })}>
                  <MonthlyBars rep={rep} currency={cur} />
                </Card>
              </>
            )}
            <div className="grid gap-5 lg:grid-cols-2">
              <Card title={t("rWhoOwes")}>
                {rep.owed_by_customer.length === 0 ? <p className="text-sm text-muted">{t("rNobodyOwes")}</p> : (
                  <table className="w-full text-sm" data-testid="r-owed-table">
                    <thead className="text-xs text-muted"><tr><th className="pb-2 text-start font-semibold">{t("rCustomer")}</th><th className="pb-2 text-end font-semibold">{t("rOwed")}</th><th className="pb-2 text-end font-semibold">{t("rOverdue")}</th></tr></thead>
                    <tbody>
                      {rep.owed_by_customer.map((w) => (
                        <tr key={`${w.name}-${w.currency}-${w.id}`} className="border-t border-border">
                          <td className="py-2">
                            {w.kind && w.id ? <Link href={`/${w.kind === "lead" ? "leads" : "clients"}/${w.id}`} className="hover:underline"><bdi>{w.name}</bdi></Link> : <bdi>{w.name}</bdi>}
                            <span className="block text-xs text-muted">{t("rInvoicesCount", { n: w.invoices })}</span>
                          </td>
                          <td className="py-2 text-end tabular-nums"><bdi dir="ltr">{money(w.owed, w.currency)}</bdi></td>
                          <td className={`py-2 text-end tabular-nums ${Number(w.overdue) > 0 ? "font-semibold text-danger" : "text-muted"}`}><bdi dir="ltr">{money(w.overdue, w.currency)}</bdi></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Card>
              <Card title={t("rQuotations")}>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="r-quotations">
                  <Tile label={t("rWritten")} value={String(q.written)} />
                  <Tile label={td("qst_accepted", "accepted")} value={String(q.by_status.accepted)} />
                  <Tile label={td("qst_rejected", "rejected")} value={String(q.by_status.rejected)} />
                  <Tile label={t("rWinRate")} value={q.win_rate === null ? "—" : `${q.win_rate}%`} testid="r-winrate" />
                </div>
                <p className="mt-3 text-xs text-muted">{t("rWinRateHint")}</p>
                {Object.keys(q.accepted_value).length > 0 && (
                  <p className="mt-2 text-sm">
                    {t("rAcceptedValue")}: <bdi dir="ltr" className="font-semibold">{Object.entries(q.accepted_value).map(([c, v]) => money(v, c)).join(" + ")}</bdi>
                  </p>
                )}
              </Card>
              <Card title={t("rTopServices")}>
                {rep.top_services.length === 0 ? <p className="text-sm text-muted">{t("rNoSales")}</p> : (
                  <table className="w-full text-sm" data-testid="r-services">
                    <tbody>
                      {rep.top_services.map((s) => (
                        <tr key={`${s.code}-${s.name}-${s.currency}`} className="border-t border-border first:border-0">
                          <td className="py-2"><bdi>{s.name}</bdi>{s.code && <>{" "}<bdi className="font-mono text-xs text-muted">{s.code}</bdi></>}<span className="block text-xs text-muted">{t("rInQuotations", { n: s.quotations })}</span></td>
                          <td className="py-2 text-end font-semibold tabular-nums"><bdi dir="ltr">{money(s.amount, s.currency)}</bdi></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Card>
              <Card title={t("rMethods")}>
                {rep.payment_methods.length === 0 ? <p className="text-sm text-muted">{t("rNoPayments")}</p> : (
                  <table className="w-full text-sm" data-testid="r-methods">
                    <tbody>
                      {rep.payment_methods.map((m) => (
                        <tr key={`${m.method}-${m.currency}`} className="border-t border-border first:border-0">
                          <td className="py-2">{td(`pm_${m.method}`, m.method)}<span className="block text-xs text-muted">{t("rPaymentsCount", { n: m.payments })}</span></td>
                          <td className="py-2 text-end font-semibold tabular-nums"><bdi dir="ltr">{money(m.amount, m.currency)}</bdi></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Card>
            </div>
            <p className="text-xs text-muted">{t("rNote")}</p>
          </div>
        );
      })()}
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <ReportsPage />
    </Guard>
  );
}
