"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApprovalForm, approvalStatusTone, RiskBadge, TimeLeft } from "@/components/approvals/approval-form";
import { EmergencyControl } from "@/components/approvals/emergency";
import { Guard } from "@/components/shell/app-shell";
import { Badge, Button, Card, Dialog, ErrorBox, PageHeader, Skeleton, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { APPROVAL_STATUSES, type ApprovalPage, type ApprovalQuery, listApprovals } from "@/lib/api";
import { formatNumber, formatShortDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const PAGE_SIZE = 25;
const selectClass = "h-10 border border-border bg-surface px-3 text-sm outline-none focus:border-primary";
const ACTIONS = ["email.send", "client.contact", "social.publish", "proposal.send", "payment.make", "website.modify", "data.delete", "team.announce"];

function ApprovalsPage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState<ApprovalQuery>({ sort: "expiring", status: "pending", offset: 0 });
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    const id = setTimeout(() => setQuery((q) => (q.q === search.trim() ? q : { ...q, q: search.trim(), offset: 0 })), 300);
    return () => clearTimeout(id);
  }, [search]);
  const key = JSON.stringify(query);
  const load = useCallback(() => listApprovals({ ...(JSON.parse(key) as ApprovalQuery), limit: PAGE_SIZE }), [key]);
  const { state, reload } = useApi(load);
  const [last, setLast] = useState<ApprovalPage | null>(null);
  if (state.kind === "ready" && state.data !== last) setLast(state.data);
  const data = state.kind === "ready" ? state.data : state.kind === "loading" ? last : null;
  const set = (k: keyof ApprovalQuery) => (e: { target: { value: string } }) => setQuery((q) => ({ ...q, [k]: e.target.value, offset: 0 }));
  const n = (v: number) => formatNumber(lang, v);
  const filtered = Boolean(query.q || query.action || query.mine || (query.status && query.status !== "pending"));

  return (
    <>
      <PageHeader
        title={t("apTitle")}
        subtitle={t("apSubtitle")}
        action={
          session.can("approvals.request") ? (
            <Button variant="primary" onClick={() => setCreating(true)} data-testid="approval-new">
              + {t("apNew")}
            </Button>
          ) : (
            <Badge>{t("readOnly")}</Badge>
          )
        }
      />
      <div className="mb-6">
        <EmergencyControl />
      </div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("apSearch")} aria-label={t("apSearch")} className={`${selectClass} w-full max-w-sm`} data-testid="approval-search" />
        <select value={query.status ?? ""} onChange={set("status")} aria-label={t("clStatus")} className={selectClass} data-testid="approval-filter-status">
          <option value="">{t("apAllStatuses")}</option>
          {APPROVAL_STATUSES.map((s) => (
            <option key={s} value={s}>
              {td(`astatus_${s}`, s)}
            </option>
          ))}
        </select>
        <select value={query.action ?? ""} onChange={set("action")} aria-label={t("apAction")} className={selectClass} data-testid="approval-filter-action">
          <option value="">{t("apAllActions")}</option>
          {ACTIONS.map((a) => (
            <option key={a} value={a}>
              {td(`perm_${a}`, a)}
            </option>
          ))}
        </select>
        <label className="inline-flex h-10 items-center gap-2 border border-border bg-surface px-3 text-sm">
          <input type="checkbox" checked={Boolean(query.mine)} onChange={(e) => setQuery((q) => ({ ...q, mine: e.target.checked, offset: 0 }))} className="h-4 w-4 accent-[#1d56f8]" data-testid="approval-filter-mine" />
          {t("apMine")}
        </label>
        <select value={query.sort} onChange={set("sort")} aria-label="sort" className={selectClass}>
          <option value="expiring">{t("apSortExpiring")}</option>
          <option value="newest">{t("apSortNewest")}</option>
        </select>
      </div>

      {state.kind === "loading" && !data && <Skeleton className="h-60 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {data && (
        <Card className={`p-0 transition-opacity ${state.kind === "loading" ? "opacity-60" : ""}`}>
          {data.total === 0 ? (
            <p className="p-8 text-center text-sm text-muted" data-testid="approvals-empty">
              {filtered ? t("apNoResults") : t("apEmpty")}
            </p>
          ) : (
            <>
              <ul className="divide-y divide-border" data-testid="approvals-list">
                {data.items.map((a) => (
                  <li key={a.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3 hover:bg-surface-2">
                    <div className="min-w-0">
                      <Link href={`/approvals/${a.id}`} dir="auto" className="font-semibold hover:text-primary hover:underline" data-testid="approval-link">
                        {a.title}
                      </Link>
                      <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
                        <bdi className="font-mono">{a.code}</bdi>
                        <span>· {td(`perm_${a.action}`, a.action)}</span>
                        <span>
                          · {a.requested_by_workflow
                            ? `${a.requested_by_workflow.name} (${t("apWorkflowBadge")})`
                            : a.requested_by_agent
                              ? `${a.requested_by_agent.name} (${t("apAgentBadge")})`
                              : a.requested_by_user?.full_name ?? "—"}
                        </span>
                        <bdi className="tabular-nums">· {formatShortDateTime(lang, a.created_at)}</bdi>
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <RiskBadge risk={a.risk} />
                      <Badge tone={approvalStatusTone(a.status)}>{td(`astatus_${a.status}`, a.status)}</Badge>
                      {(a.status === "pending" || a.status === "approved") && <TimeLeft iso={a.expires_at} />}
                    </div>
                  </li>
                ))}
              </ul>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 text-sm">
                <span className="text-muted tabular-nums">{t("clShowing", { from: n(data.offset + 1), to: n(data.offset + data.items.length), total: n(data.total) })}</span>
                <div className="flex gap-2">
                  <Button disabled={data.offset === 0} onClick={() => setQuery((q) => ({ ...q, offset: Math.max(0, (q.offset ?? 0) - PAGE_SIZE) }))}>
                    {t("clPrev")}
                  </Button>
                  <Button disabled={data.offset + data.items.length >= data.total} onClick={() => setQuery((q) => ({ ...q, offset: (q.offset ?? 0) + PAGE_SIZE }))}>
                    {t("clNext")}
                  </Button>
                </div>
              </div>
            </>
          )}
        </Card>
      )}

      <Dialog title={t("apNew")} open={creating} onClose={() => setCreating(false)} testId="approval-dialog" wide>
        <ApprovalForm
          onCancel={() => setCreating(false)}
          onSaved={(a) => {
            setCreating(false);
            router.push(`/approvals/${a.id}`);
          }}
        />
      </Dialog>
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <ApprovalsPage />
    </Guard>
  );
}
