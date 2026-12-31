"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { FollowUpChip, LeadForm, PriorityBadge, stageTone } from "@/components/leads/lead-form";
import { Guard } from "@/components/shell/app-shell";
import { Badge, Button, Card, Dialog, ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  CLIENT_SOURCES,
  getLeadSummary,
  LEAD_STAGES,
  type LeadItem,
  type LeadPage,
  type LeadQuery,
  type LeadStage,
  type LeadSummary,
  listLeads,
  LEAD_PRIORITIES,
  OPEN_STAGES,
} from "@/lib/api";
import { formatMoney, formatNumber } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const PAGE_SIZE = 25;
const selectClass = "h-10 border border-border bg-surface px-3 text-sm outline-none focus:border-primary";

function Money({ value }: { value: Record<string, string> }) {
  const { lang } = usePrefs();
  const parts = Object.entries(value).filter(([, v]) => Number(v) > 0);
  if (!parts.length) return <span className="text-muted">—</span>;
  return (
    <span className="inline-flex flex-wrap gap-x-2">
      {parts.map(([cur, v]) => (
        <bdi key={cur} dir="ltr" className="tabular-nums">
          {formatMoney(lang, v, cur)}
        </bdi>
      ))}
    </span>
  );
}

function LeadCard({ lead }: { lead: LeadItem }) {
  const { lang } = usePrefs();
  return (
    <Link
      href={`/leads/${lead.id}`}
      className="block border border-border bg-surface p-3 transition-colors hover:border-primary"
      data-testid="lead-card"
    >
      <p className="flex flex-wrap items-center gap-1.5 font-semibold">
        <span dir="auto">{lead.name}</span>
        <PriorityBadge priority={lead.priority} />
        {lead.score !== null && <Badge tone="primary">{lead.score}</Badge>}
      </p>
      {lead.service && (
        <p className="mt-0.5 text-xs text-muted" dir="auto">
          {lead.service}
        </p>
      )}
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
        {lead.estimated_value ? <bdi dir="ltr" className="font-semibold tabular-nums">{formatMoney(lang, lead.estimated_value, lead.currency)}</bdi> : <span />}
        {lead.owner && <span className="text-muted">{lead.owner.full_name}</span>}
      </div>
      {lead.next_follow_up_at && (
        <div className="mt-2 border-t border-border pt-2">
          <FollowUpChip iso={lead.next_follow_up_at} />
        </div>
      )}
    </Link>
  );
}

function Board({ summary, onNew }: { summary: LeadSummary; onNew: () => void }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const load = useCallback(() => listLeads({ stage: "open", sort: "follow_up", limit: 200 }), []);
  const { state, reload } = useApi(load);
  const errorMessage = useErrorMessage();
  if (state.kind === "loading") return <Skeleton className="h-96 w-full" />;
  if (state.kind === "error") return <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />;
  const byStage = (s: LeadStage) => state.data.items.filter((l) => l.stage === s);
  const total = LEAD_STAGES.reduce((n, s) => n + summary.stages[s].count, 0);
  if (total === 0)
    return (
      <Card>
        <div className="p-6 text-center text-sm text-muted" data-testid="leads-empty">
          <p>{t("ldEmpty")}</p>
          {session.can("leads.manage") && (
            <Button variant="primary" className="mt-4" onClick={onNew}>
              + {t("ldNew")}
            </Button>
          )}
        </div>
      </Card>
    );
  return (
    <>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4" data-testid="lead-board">
        {OPEN_STAGES.map((s) => {
          const items = byStage(s);
          return (
            <section key={s} className="min-w-0 border border-border bg-surface-2" aria-labelledby={`col-${s}`} data-testid={`lead-col-${s}`}>
              <header className="border-b border-border p-3">
                <div className="flex items-center justify-between gap-2">
                  <h2 id={`col-${s}`} className="text-sm font-semibold">
                    {td(`lstage_${s}`, s)}
                  </h2>
                  <Badge tone={stageTone(s)}>{formatNumber(lang, summary.stages[s].count)}</Badge>
                </div>
                <p className="mt-1 text-xs text-muted">
                  <Money value={summary.stages[s].value} />
                </p>
              </header>
              <div className="grid gap-2 p-2">
                {items.length === 0 && <p className="p-2 text-center text-xs text-muted">{t("ldColumnEmpty")}</p>}
                {items.map((l) => (
                  <LeadCard key={l.id} lead={l} />
                ))}
              </div>
            </section>
          );
        })}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
        <span className="label">{t("ldClosed")}</span>
        {(["won", "lost", "not_relevant"] as const).map((s) => (
          <span key={s} className="inline-flex items-center gap-2" data-testid={`lead-closed-${s}`}>
            <Badge tone={stageTone(s)}>{td(`lstage_${s}`, s)}</Badge>
            <span className="tabular-nums">{formatNumber(lang, summary.stages[s].count)}</span>
            {s === "won" && <Money value={summary.stages.won.value} />}
          </span>
        ))}
      </div>
    </>
  );
}

function List({ initialStage }: { initialStage?: string }) {
  const { t, td, lang } = usePrefs();
  const errorMessage = useErrorMessage();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState<LeadQuery>({ sort: "recent", offset: 0, stage: initialStage ?? "" });
  useEffect(() => {
    const id = setTimeout(() => setQuery((q) => (q.q === search.trim() ? q : { ...q, q: search.trim(), offset: 0 })), 300);
    return () => clearTimeout(id);
  }, [search]);
  const load = useCallback(() => listLeads({ ...query, limit: PAGE_SIZE }), [query]);
  const { state, reload } = useApi(load);
  const [last, setLast] = useState<LeadPage | null>(null);
  if (state.kind === "ready" && state.data !== last) setLast(state.data);
  const data = state.kind === "ready" ? state.data : state.kind === "loading" ? last : null;
  const set = (k: keyof LeadQuery) => (e: { target: { value: string } }) => setQuery((q) => ({ ...q, [k]: e.target.value, offset: 0 }));
  const n = (v: number) => formatNumber(lang, v);
  const filtered = Boolean(query.q || query.stage || query.source || query.follow_up || query.priority);

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t("ldSearch")}
          aria-label={t("ldSearch")}
          className={`${selectClass} w-full max-w-sm`}
          data-testid="lead-search"
        />
        <select value={query.stage ?? ""} onChange={set("stage")} aria-label={t("ldStage")} className={selectClass} data-testid="lead-filter-stage">
          <option value="">{t("ldAllStages")}</option>
          <option value="open">{t("ldOpenStages")}</option>
          {LEAD_STAGES.map((s) => (
            <option key={s} value={s}>
              {td(`lstage_${s}`, s)}
            </option>
          ))}
        </select>
        <select value={query.follow_up ?? ""} onChange={set("follow_up")} aria-label={t("ldFollowUp")} className={selectClass} data-testid="lead-filter-followup">
          <option value="">{t("ldAllFollowUps")}</option>
          <option value="overdue">{t("ldFuOverdue")}</option>
          <option value="today">{t("ldFuToday")}</option>
          <option value="week">{t("ldFuWeek")}</option>
          <option value="none">{t("ldFuNone")}</option>
        </select>
        <select value={query.source ?? ""} onChange={set("source")} aria-label={t("clSource")} className={selectClass} data-testid="lead-filter-source">
          <option value="">{t("clAllSources")}</option>
          {CLIENT_SOURCES.map((s) => (
            <option key={s} value={s}>
              {td(`csource_${s}`, s)}
            </option>
          ))}
        </select>
        <select value={query.priority ?? ""} onChange={set("priority")} aria-label={t("ldPriority")} className={selectClass} data-testid="lead-filter-priority">
          <option value="">{t("ldAllPriorities")}</option>
          {LEAD_PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {td(`lprio_${p}`, p)}
            </option>
          ))}
        </select>
        <select value={query.sort} onChange={set("sort")} aria-label="sort" className={selectClass} data-testid="lead-sort">
          <option value="recent">{t("ldSortRecent")}</option>
          <option value="follow_up">{t("ldSortFollowUp")}</option>
          <option value="value">{t("ldSortValue")}</option>
          <option value="name">{t("ldSortName")}</option>
          <option value="score">{t("ldSortScore")}</option>
        </select>
      </div>
      {state.kind === "loading" && !data && <Skeleton className="h-80 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {data && (
        <Card className={`p-0 transition-opacity ${state.kind === "loading" ? "opacity-60" : ""}`}>
          {data.total === 0 ? (
            <p className="p-8 text-center text-sm text-muted" data-testid="leads-empty">
              {filtered ? t("ldNoResults") : t("ldEmpty")}
            </p>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[820px] text-sm" data-testid="leads-list">
                  <thead>
                    <tr className="label border-b border-border bg-surface-2">
                      <th className="px-4 py-2.5 text-start font-semibold">{t("ldName")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("ldStage")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("ldScore")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("ldValue")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("ldFollowUp")}</th>
                      <th className="px-4 py-2.5 text-start font-semibold">{t("clColOwner")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((l) => (
                      <tr key={l.id} className="border-b border-border last:border-0 hover:bg-surface-2">
                        <td className="px-4 py-3">
                          <Link href={`/leads/${l.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline" data-testid="lead-link">
                            {l.name}
                          </Link>
                          <p className="text-xs text-muted" dir="auto">
                            {l.service ?? td(`csource_${l.source}`, l.source)}
                          </p>
                        </td>
                        <td className="px-4 py-3">
                          <span className="flex flex-wrap gap-1">
                            <Badge tone={stageTone(l.stage)}>{td(`lstage_${l.stage}`, l.stage)}</Badge>
                            <PriorityBadge priority={l.priority} />
                          </span>
                        </td>
                        <td className="px-4 py-3 tabular-nums" data-testid="lead-score-cell">{l.score ?? <span className="text-muted">—</span>}</td>
                        <td className="px-4 py-3 tabular-nums">{l.estimated_value ? <bdi dir="ltr">{formatMoney(lang, l.estimated_value, l.currency)}</bdi> : <span className="text-muted">—</span>}</td>
                        <td className="px-4 py-3">{l.next_follow_up_at ? <FollowUpChip iso={l.next_follow_up_at} /> : <span className="text-muted">—</span>}</td>
                        <td className="px-4 py-3">{l.owner?.full_name ?? <span className="text-muted">—</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 text-sm">
                <span className="text-muted tabular-nums" data-testid="leads-range">
                  {t("clShowing", { from: n(data.offset + 1), to: n(data.offset + data.items.length), total: n(data.total) })}
                </span>
                <div className="flex gap-2">
                  <Button disabled={data.offset === 0} onClick={() => setQuery((q) => ({ ...q, offset: Math.max(0, (q.offset ?? 0) - PAGE_SIZE) }))}>
                    {t("clPrev")}
                  </Button>
                  <Button disabled={data.offset + data.items.length >= data.total} onClick={() => setQuery((q) => ({ ...q, offset: (q.offset ?? 0) + PAGE_SIZE }))} data-testid="leads-next">
                    {t("clNext")}
                  </Button>
                </div>
              </div>
            </>
          )}
        </Card>
      )}
    </>
  );
}

function LeadsPage() {
  const { t, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const canManage = session.can("leads.manage");
  const [view, setView] = useState<"board" | "list">("board");
  const [creating, setCreating] = useState(false);
  const { state, reload } = useApi(getLeadSummary);

  return (
    <>
      <PageHeader
        title={t("ldTitle")}
        subtitle={t("ldSubtitle")}
        action={
          canManage ? (
            <div className="flex flex-wrap gap-2">
              <Link href="/leads/reports" className="inline-flex h-10 items-center border border-border px-4 text-sm font-semibold hover:bg-surface-2" data-testid="lead-reports-link">
                {t("navLeadReports")}
              </Link>
              <Link href="/leads/campaigns" className="inline-flex h-10 items-center border border-border px-4 text-sm font-semibold hover:bg-surface-2" data-testid="campaigns-link">
                {t("navLeadCampaigns")}
              </Link>
              <Link href="/leads/do-not-contact" className="inline-flex h-10 items-center border border-border px-4 text-sm font-semibold hover:bg-surface-2" data-testid="dnc-link">
                {t("dncLink")}
              </Link>
              <Button variant="primary" onClick={() => setCreating(true)} data-testid="lead-new">
                + {t("ldNew")}
              </Button>
            </div>
          ) : (
            <Badge>{t("readOnly")}</Badge>
          )
        }
      />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex border border-border" role="group" aria-label={t("ldTitle")}>
          {(["board", "list"] as const).map((v) => (
            <button
              key={v}
              type="button"
              aria-pressed={view === v}
              onClick={() => setView(v)}
              className={`h-9 px-4 text-sm font-semibold ${view === v ? "bg-primary text-white" : "hover:bg-surface-2"}`}
              data-testid={`lead-view-${v}`}
            >
              {v === "board" ? t("ldBoard") : t("ldList")}
            </button>
          ))}
        </div>
        {state.kind === "ready" && (
          <p className="text-sm" data-testid="lead-pipeline-total">
            <span className="text-muted">{t("ldPipelineValue")}: </span>
            <span className="font-semibold">{formatNumber(lang, state.data.open)}</span>
            <span className="text-muted"> · </span>
            <Money value={state.data.open_value} />
          </p>
        )}
      </div>

      {state.kind === "loading" && <Skeleton className="h-96 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && (view === "board" ? <Board summary={state.data} onNew={() => setCreating(true)} /> : <List />)}

      <Dialog title={t("ldNew")} open={creating} onClose={() => setCreating(false)} testId="lead-dialog" wide>
        <LeadForm
          onCancel={() => setCreating(false)}
          onSaved={(l) => {
            setCreating(false);
            router.push(`/leads/${l.id}`);
          }}
        />
      </Dialog>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <LeadsPage />
    </Guard>
  );
}
