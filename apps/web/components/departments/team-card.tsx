"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { Button, Card, ErrorBox, inputClass, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { getTeam, runFollowup, setTeam, type TeamFollowup, type TeamPerson, type TeamTaskRow } from "@/lib/api";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

type ListKey = "overdue" | "waiting_review" | "failed" | "working" | "unassigned";
const LISTS: { key: ListKey; label: "tlWaiting" | "tlOverdue" | "tlFailed" | "tlUnassigned" | "tlWorking"; tone: string }[] = [
  { key: "waiting_review", label: "tlWaiting", tone: "text-primary" },
  { key: "overdue", label: "tlOverdue", tone: "text-danger" },
  { key: "failed", label: "tlFailed", tone: "text-danger" },
  { key: "unassigned", label: "tlUnassigned", tone: "text-warn" },
  { key: "working", label: "tlWorking", tone: "text-muted" },
];

/** Phase 12.3: the department's team leader, what it does by itself, and its follow-up as it stands now. */
export function TeamCard({ deptKey, onChanged }: { deptKey: string; onChanged: () => void }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const load = useCallback(() => getTeam(deptKey), [deptKey]);
  const { state, reload, setData } = useApi(load);
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<TeamFollowup | null>(null);
  const canManage = session.can("departments.manage");
  const canRun = session.can("tasks.manage");
  const nm = (p: TeamPerson | null) => (p ? (lang === "ar" ? p.name_ar ?? p.name : p.name) : "");

  if (state.kind === "loading") return <Card title={t("tlTitle")}><Skeleton className="h-32 w-full" /></Card>;
  if (state.kind === "error") return <Card title={t("tlTitle")}><ErrorBox message={errorMessage(state)} onRetry={() => void reload()} /></Card>;
  const f = state.data;

  async function save(body: Parameters<typeof setTeam>[1]) {
    setBusy(true);
    setError(null);
    const before = f;
    if (body.auto_assign !== undefined || body.auto_start !== undefined) setData({ ...f, ...body } as TeamFollowup);  // the box ticks at once
    try {
      setData(await setTeam(deptKey, body));
      onChanged();
    } catch (err) {
      setData(before);
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function followNow() {
    setBusy(true);
    setError(null);
    try {
      const r = await runFollowup(deptKey);
      setResult(r);
      setData(r);
      onChanged();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const row = (x: TeamTaskRow) => (
    <li key={x.id} className="flex flex-wrap items-baseline justify-between gap-2 py-1.5 text-sm">
      <Link href={`/tasks/${x.id}`} className="min-w-0 hover:text-primary hover:underline">
        <bdi className="font-mono text-xs text-muted">{x.code}</bdi> <bdi>{x.title}</bdi>
      </Link>
      <span className="text-xs text-muted">
        {x.agent ? <bdi>{nm(x.agent)}</bdi> : "—"}
        {x.days_overdue ? ` · ${t("tlDaysLate", { n: x.days_overdue })}` : ""}
      </span>
    </li>
  );

  const count = (k: ListKey) => f[`${k}_count` as `${ListKey}_count`];
  const shown = LISTS.filter((l) => count(l.key) > 0);

  return (
    <Card title={t("tlTitle")} id="team-title">
      <div className="grid gap-5" data-testid="team-card">
        {f.members.length === 0 ? (
          <p className="text-sm text-muted">{t("tlNoMembers")}</p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label block" htmlFor="team-lead">{t("tlLead")}</label>
              {canManage ? (
                <select
                  id="team-lead"
                  className={`${inputClass} mt-1`}
                  value={f.lead?.id ?? ""}
                  disabled={busy}
                  onChange={(e) => void save({ lead_agent_id: e.target.value || null })}
                  data-testid="team-lead"
                >
                  <option value="">—</option>
                  {f.members.map((m) => (
                    <option key={m.key} value={m.id}>{nm(m)}</option>
                  ))}
                </select>
              ) : (
                <p className="mt-1 text-sm font-semibold" data-testid="team-lead">{f.lead ? nm(f.lead) : "—"}</p>
              )}
              {!f.lead && <p className="mt-1 text-xs text-muted">{t("tlNoLead")}</p>}
            </div>
            <div>
              <span className="label block">{t("tlTeam")}</span>
              <p className="mt-1 text-sm" data-testid="team-members">{f.members.map((m) => nm(m)).join("، ")}</p>
            </div>
          </div>
        )}

        {canManage && f.lead && (
          <div className="grid gap-2 text-sm">
            <label className="flex items-start gap-2">
              <input type="checkbox" className="mt-1" checked={f.auto_assign} disabled={busy} onChange={(e) => void save({ auto_assign: e.target.checked })} data-testid="team-auto-assign" />
              <span>{t("tlAutoAssign")}</span>
            </label>
            <label className="flex items-start gap-2">
              <input type="checkbox" className="mt-1" checked={f.auto_start} disabled={busy} onChange={(e) => void save({ auto_start: e.target.checked })} data-testid="team-auto-start" />
              <span>
                {t("tlAutoStart")}
                <span className="block text-xs text-muted">{t("tlAutoStartNote")}</span>
              </span>
            </label>
          </div>
        )}

        {Boolean(error) && <ErrorBox message={errorText(error)} />}

        {result && (
          <p className="text-sm font-semibold" role="status" data-testid="team-result">
            {result.assigned.length ? t("tlAssignedN", { n: result.assigned.length }) : t("tlNothingNew")}
            {result.started.length > 0 && ` ${t("tlStartedN", { n: result.started.length })}`}
          </p>
        )}

        {shown.length === 0 ? (
          <p className="text-sm text-muted" data-testid="team-all-good">{t("tlAllGood")}</p>
        ) : (
          <div className="grid gap-4 md:grid-cols-2" data-testid="team-lists">
            {shown.map((l) => {
              const items = f[l.key];
              const more = count(l.key) - items.length;
              return (
                <div key={l.key} data-testid={`team-list-${l.key}`}>
                  <h3 className={`text-sm font-bold ${l.tone}`}>
                    {t(l.label)} <span className="tabular-nums">({count(l.key)})</span>
                  </h3>
                  <ul className="mt-1 divide-y divide-border">{items.map(row)}</ul>
                  {more > 0 && <p className="mt-1 text-xs text-muted">{t("tlMore", { n: more })}</p>}
                </div>
              );
            })}
          </div>
        )}

        {canRun && f.lead && (
          <div className="flex flex-wrap items-center gap-3 border-t border-border pt-4">
            <Button variant="primary" onClick={() => void followNow()} disabled={busy} data-testid="team-run">
              {t("tlRun")}
            </Button>
            <p className="flex-1 text-xs text-muted">{t("tlRunHint")}</p>
          </div>
        )}
      </div>
    </Card>
  );
}
