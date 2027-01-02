"use client";

/** Phase 13.3: the lead generation report — found → contacted → replied → won, messages, campaigns, what works. */
import Link from "next/link";
import { useCallback, useMemo, useState } from "react";
import { IconChevron } from "@/components/icons";
import { formatDay } from "@/components/quotations/quotation-document";
import { Button, Card, ErrorBox, inputClass, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { type BreakdownRow, getLeadReport, LEAD_STAGES, type LeadReport } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";

type Preset = "7" | "30" | "90" | "365" | "custom";
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAgo = (n: number) => iso(new Date(Date.now() - n * 86400000));
const pct = (v: number | null) => (v == null ? "—" : `${v}%`);

function Tile({ label, value, sub, testid }: { label: string; value: string | number; sub?: string; testid?: string }) {
  return (
    <div className="border border-border bg-surface p-4" data-testid={testid}>
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1 text-2xl font-bold tabular-nums"><bdi dir="ltr">{value}</bdi></p>
      {sub && <p className="mt-0.5 text-xs text-muted">{sub}</p>}
    </div>
  );
}

/** Horizontal bars, one hue (magnitude), each labelled with its value; the numbers are the table. */
function Bars({ rows, testid }: { rows: { label: string; value: number; note?: string }[]; testid: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="grid gap-2" data-testid={testid}>
      {rows.map((r) => (
        <li key={r.label} className="grid grid-cols-[9rem_1fr_auto] items-center gap-3 text-sm sm:grid-cols-[11rem_1fr_auto]">
          <span className="truncate" dir="auto">{r.label}</span>
          <span className="h-3 rounded-e bg-surface-2" aria-hidden="true">
            <span className="block h-3 rounded-e bg-primary" style={{ width: `${(r.value / max) * 100}%`, minWidth: r.value ? 4 : 0 }} />
          </span>
          <span className="tabular-nums">
            <bdi>{r.value}</bdi>
            {r.note && <span className="text-xs text-muted"> · {r.note}</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}

function Breakdown({ rows, title, testid }: { rows: BreakdownRow[]; title: string; testid: string }) {
  const { t } = usePrefs();
  if (!rows.length) return null;
  return (
    <Card title={title}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[520px] text-sm" data-testid={testid}>
          <thead>
            <tr className="label border-b border-border">
              <th className="py-2 text-start">{title}</th>
              <th className="py-2 text-end">{t("lrFound")}</th>
              <th className="py-2 text-end">{t("lrContacted")}</th>
              <th className="py-2 text-end">{t("lrReplied")}</th>
              <th className="py-2 text-end">{t("lrWon")}</th>
              <th className="py-2 text-end">{t("lrReplyRate")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name} className="border-b border-border last:border-0">
                <td className="py-1.5" dir="auto">{r.name}</td>
                <td className="py-1.5 text-end tabular-nums">{r.found}</td>
                <td className="py-1.5 text-end tabular-nums">{r.contacted}</td>
                <td className="py-1.5 text-end tabular-nums">{r.replied}</td>
                <td className="py-1.5 text-end tabular-nums">{r.won}</td>
                <td className={`py-1.5 text-end tabular-nums ${r.ranked ? "font-semibold" : "text-muted"}`}>{pct(r.reply_rate)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-muted">{t("lrSmallSample")}</p>
    </Card>
  );
}

export function LeadReportPage() {
  const { t, td, lang } = usePrefs();
  const errorMessage = useErrorMessage();
  const [preset, setPreset] = useState<Preset>("30");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const invalid = preset === "custom" && Boolean(from && to && from > to);
  const range = useMemo(
    () => (preset === "custom" ? (invalid ? { from: daysAgo(29) } : { from: from || undefined, to: to || undefined }) : { from: daysAgo(Number(preset) - 1) }),
    [preset, from, to, invalid],
  );
  const load = useCallback(() => getLeadReport(range), [range]);
  const { state, reload } = useApi(load);

  return (
    <>
      <Link href="/leads" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
        <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
        {t("navLeads")}
      </Link>
      <PageHeader title={t("lrTitle")} subtitle={t("lrSubtitle")} action={<Button onClick={() => window.print()}>{t("qPrint")}</Button>} />
      <div className="mb-5 flex flex-wrap items-end gap-2 print:hidden" data-testid="lr-period">
        {(["7", "30", "90", "365", "custom"] as Preset[]).map((p) => (
          <Button key={p} variant={preset === p ? "primary" : "secondary"} onClick={() => setPreset(p)} data-testid={`lr-preset-${p}`}>{t(`lrPreset_${p}`)}</Button>
        ))}
        {preset === "custom" && (
          <>
            <label className="grid gap-1 text-xs text-muted">{t("rFrom")}<input type="date" value={from} onChange={(e) => setFrom(e.target.value)} className={`${inputClass} !w-40`} /></label>
            <label className="grid gap-1 text-xs text-muted">{t("rTo")}<input type="date" value={to} onChange={(e) => setTo(e.target.value)} className={`${inputClass} !w-40`} /></label>
          </>
        )}
      </div>
      {invalid && <p role="alert" className="text-sm text-danger">{t("err_period_invalid")}</p>}
      {state.kind === "loading" && <Skeleton className="h-96 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && <Report r={state.data} lang={lang} t={t} td={td} />}
    </>
  );
}

function Report({ r, lang, t, td }: { r: LeadReport; lang: "ar" | "en"; t: ReturnType<typeof usePrefs>["t"]; td: ReturnType<typeof usePrefs>["td"] }) {
  const tt = r.totals;
  const m = r.messages;
  const n = r.now;
  const empName = (e: { name: string; name_ar: string | null }) => (lang === "ar" && e.name_ar) || e.name;
  return (
    <div className="print-light grid gap-5" data-print-root data-testid="lr-report">
      <p className="text-sm text-muted">{t("rPeriod", { from: formatDay(lang, r.period.from), to: formatDay(lang, r.period.to) })}</p>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Tile label={t("lrFound")} value={tt.found} testid="lr-found" />
        <Tile label={t("lrContacted")} value={tt.contacted} sub={t("lrOfFound", { p: pct(tt.contact_rate) })} testid="lr-contacted" />
        <Tile label={t("lrReplied")} value={tt.replied} sub={t("lrOfContacted", { p: pct(tt.reply_rate) })} testid="lr-replied" />
        <Tile label={t("lrWon")} value={tt.won} sub={t("lrOfFound", { p: pct(tt.win_rate) })} testid="lr-won" />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card title={t("lrFunnel")}>
          <Bars testid="lr-funnel" rows={[
            { label: t("lrFound"), value: tt.found },
            { label: t("lrContacted"), value: tt.contacted, note: pct(tt.contact_rate) },
            { label: t("lrReplied"), value: tt.replied, note: pct(tt.reply_rate) },
            { label: t("lrWon"), value: tt.won },
          ]} />
          {Object.keys(r.by_source).length > 0 && (
            <p className="mt-3 text-xs text-muted">
              {t("lrSources")}: {Object.entries(r.by_source).map(([k, v]) => `${td(`csource_${k}`, k)} ${v}`).join(" · ")}
            </p>
          )}
        </Card>
        <Card title={t("lrMessages")}>
          <div className="grid gap-3 text-sm" data-testid="lr-messages">
            <p>
              <span className="text-2xl font-bold tabular-nums">{m.sent}</span> {t("lrSent")}
              {m.automatic > 0 && <span className="text-muted"> · {t("lrAutomatic", { n: m.automatic })}</span>}
              {m.by_channel.whatsapp > 0 && <span className="text-muted" data-testid="lr-whatsapp"> · {t("lrWhatsapp", { n: m.by_channel.whatsapp })}</span>}
            </p>
            {m.leads_written > 0 && <p data-testid="lr-written">{t("lrWrittenReplied", { r: m.leads_replied, n: m.leads_written, p: pct(m.reply_rate) })}</p>}
            {m.by_employee.length > 0 && <Bars testid="lr-by-employee" rows={m.by_employee.map((e) => ({ label: empName(e), value: e.sent }))} />}
            <p className="text-xs text-muted">
              {Object.entries(m.by_kind).map(([k, v]) => `${t(`msgKind_${k as "outreach"}`)} ${v}`).join(" · ")}
              {m.waiting_approval > 0 && <> · <Link href="/messages" className="text-primary hover:underline">{t("lrWaiting", { n: m.waiting_approval })}</Link></>}
              {m.whatsapp_to_send > 0 && <> · <Link href="/messages" className="text-primary hover:underline">{t("lrWaToSend", { n: m.whatsapp_to_send })}</Link></>}
              {Object.entries(m.not_sent).length > 0 && <> · {Object.entries(m.not_sent).map(([k, v]) => `${t(`msgStatus_${k as "rejected"}`)} ${v}`).join(" · ")}</>}
            </p>
          </div>
        </Card>
      </div>

      <Card title={t("lrToday")}>
        <div className="grid gap-4 lg:grid-cols-2">
          <ul className="grid gap-2 text-sm" data-testid="lr-now">
            <li className={n.follow_ups_overdue ? "font-semibold text-danger" : ""}>{t("lrOverdue", { n: n.follow_ups_overdue })}</li>
            <li>{t("lrDueToday", { n: n.follow_ups_today })}</li>
            <li className={n.high_priority_new ? "font-semibold" : ""}>{t("lrHotWaiting", { n: n.high_priority_new })}</li>
            <li>{t("lrNotContacted", { n: n.not_contacted, e: n.not_contacted_with_email })}</li>
          </ul>
          <Bars testid="lr-pipeline" rows={LEAD_STAGES.filter((s) => n.pipeline[s]).map((s) => ({ label: td(`lstage_${s}`, s), value: n.pipeline[s] }))} />
        </div>
      </Card>

      {r.campaigns.length > 0 && (
        <Card title={t("lrCampaigns")}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-sm" data-testid="lr-campaigns">
              <thead>
                <tr className="label border-b border-border">
                  <th className="py-2 text-start">{t("lrCampaign")}</th>
                  <th className="py-2 text-end">{t("lrFound")}</th>
                  <th className="py-2 text-end">{t("lrContacted")}</th>
                  <th className="py-2 text-end">{t("lrReplied")}</th>
                  <th className="py-2 text-end">{t("lrWon")}</th>
                  <th className="py-2 text-end">{t("lrReplyRate")}</th>
                </tr>
              </thead>
              <tbody>
                {r.campaigns.map((c) => (
                  <tr key={c.id} className="border-b border-border last:border-0">
                    <td className="py-1.5">
                      <Link href={`/leads/campaigns/${c.id}`} className="hover:text-primary hover:underline" dir="auto">{c.name}</Link>
                      <span className="block text-xs text-muted">{t(`goal_${c.goal}`)}</span>
                    </td>
                    <td className="py-1.5 text-end tabular-nums">{c.found}</td>
                    <td className="py-1.5 text-end tabular-nums">{c.contacted}</td>
                    <td className="py-1.5 text-end tabular-nums">{c.replied}</td>
                    <td className="py-1.5 text-end tabular-nums">{c.won}</td>
                    <td className="py-1.5 text-end tabular-nums">{pct(c.reply_rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-muted">{t("lrCampaignsNote")}</p>
        </Card>
      )}

      <div className="grid gap-5">
        <Breakdown rows={r.by_industry} title={t("lrIndustry")} testid="lr-industries" />
        <Breakdown rows={r.by_city} title={t("lrCity")} testid="lr-cities" />
      </div>
      <p className="text-xs text-muted">{t("lrHow")}</p>
    </div>
  );
}
