"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { IconPlay } from "@/components/icons";
import { Guard } from "@/components/shell/app-shell";
import { Badge, Button, Card, ErrorBox, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { EngineCard } from "@/components/workflows/engine-card";
import { pick, RunStatusBadge, useScheduleText } from "@/components/workflows/shared";
import { useApi } from "@/hooks/use-api";
import { listWorkflowRuns, listWorkflows, runWorkflow, updateWorkflow, type WorkflowItem } from "@/lib/api";
import { formatRelative, formatShortDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";
import { useRouter } from "next/navigation";

function WorkflowCard({ w, onChanged }: { w: WorkflowItem; onChanged: () => void }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const schedule = useScheduleText();
  const errorText = useApiErrorText();
  const [busy, setBusy] = useState<"toggle" | "run" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [now] = useState(() => Date.now());
  const canManage = session.can("workflows.manage");

  async function toggle() {
    setBusy("toggle");
    setError(null);
    try {
      await updateWorkflow(w.key, { enabled: !w.enabled });
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  async function run() {
    setBusy("run");
    setError(null);
    try {
      const r = await runWorkflow(w.key);
      router.push(`/workflows/runs/${r.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(null);
    }
  }

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3" data-testid={`workflow-${w.key}`} data-enabled={w.enabled ? "true" : "false"}>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link href={`/workflows/${w.key}`} className="text-base font-bold hover:text-primary hover:underline" data-testid="workflow-link">
              {pick(lang, w.name, w.name_ar)}
            </Link>
            <Badge tone={w.enabled ? "accent" : "neutral"}>{w.enabled ? t("wfOn") : t("wfOff")}</Badge>
            {w.built_in && <Badge>{t("wfBuiltIn")}</Badge>}
          </div>
          <p className="mt-1 text-sm text-muted">{pick(lang, w.description, w.description_ar)}</p>
          <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-3">
            <div>
              <dt className="label">{t("wfSchedule")}</dt>
              <dd className="mt-0.5" data-testid="workflow-schedule">
                {schedule(w)} · <span className="text-muted">{t("wfSteps", { n: w.steps_count })}</span>
              </dd>
            </div>
            <div>
              <dt className="label">{t("wfNext")}</dt>
              <dd className="mt-0.5 tabular-nums" data-testid="workflow-next">
                {w.next_run_at ? (
                  <bdi>
                    {formatShortDateTime(lang, w.next_run_at)} <span className="text-muted">({formatRelative(lang, w.next_run_at, now)})</span>
                  </bdi>
                ) : (
                  t("wfNextNone")
                )}
              </dd>
            </div>
            <div>
              <dt className="label">{w.active_run ? t("wfActive") : t("wfLast")}</dt>
              <dd className="mt-0.5">
                {(() => {
                  const r = w.active_run ?? w.last_run;
                  if (!r) return <span className="text-muted">{t("wfNever")}</span>;
                  return (
                    <Link href={`/workflows/runs/${r.id}`} className="inline-flex flex-wrap items-center gap-2 hover:underline">
                      <bdi className="font-mono text-xs">{r.code}</bdi>
                      <RunStatusBadge status={r.status} />
                      <bdi className="text-xs text-muted tabular-nums">{formatRelative(lang, r.created_at, now)}</bdi>
                    </Link>
                  );
                })()}
              </dd>
            </div>
          </dl>
          {w.enabled && w.owner && (
            <p className="mt-2 text-xs text-muted">
              {t("wfOwner")}: <bdi className="font-semibold text-fg">{w.owner.full_name}</bdi>
            </p>
          )}
        </div>
        {canManage && (
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => void run()} disabled={busy !== null || w.active_run !== null} data-testid="workflow-run">
              <IconPlay className="h-3.5 w-3.5" /> {busy === "run" ? t("wfRunning") : t("wfRunNow")}
            </Button>
            <Button variant={w.enabled ? "secondary" : "primary"} onClick={() => void toggle()} disabled={busy !== null} data-testid="workflow-toggle">
              {w.enabled ? t("wfTurnOff") : t("wfTurnOn")}
            </Button>
          </div>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger" data-testid="workflow-error">
          {error}
        </p>
      )}
    </Card>
  );
}

function RecentRuns() {
  const { t, lang } = usePrefs();
  const errorMessage = useErrorMessage();
  const load = useCallback(() => listWorkflowRuns({ limit: 10 }), []);
  const { state } = useApi(load);
  return (
    <Card title={t("wfRecentRuns")} className="p-0">
      {state.kind === "loading" && <Skeleton className="m-4 h-24" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} />}
      {state.kind === "ready" && state.data.items.length === 0 && <p className="p-4 text-sm text-muted">{t("wfNoRuns")}</p>}
      {state.kind === "ready" && state.data.items.length > 0 && (
        <ul className="divide-y divide-border" data-testid="recent-runs">
          {state.data.items.map((r) => (
            <li key={r.id}>
              <Link href={`/workflows/runs/${r.id}`} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 hover:bg-surface-2" data-testid="run-row">
                <span className="min-w-0">
                  <span className="font-semibold">{pick(lang, r.workflow_name, r.workflow_name_ar)}</span>{" "}
                  <bdi className="font-mono text-xs text-muted">{r.code}</bdi>
                </span>
                <span className="flex items-center gap-2 text-xs text-muted">
                  <bdi className="tabular-nums">{formatShortDateTime(lang, r.created_at)}</bdi>
                  <RunStatusBadge status={r.status} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function WorkflowsPage() {
  const { t } = usePrefs();
  const errorMessage = useErrorMessage();
  const { state, reload } = useApi(listWorkflows);
  const [version, setVersion] = useState(0);
  const changed = () => {
    void reload();
    setVersion((v) => v + 1);
  };

  return (
    <>
      <PageHeader title={t("wfTitle")} subtitle={t("wfSubtitle")} />
      <EngineCard />
      {state.kind === "loading" && <Skeleton className="h-60 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {state.kind === "ready" && (
        <div className="grid gap-4" data-testid="workflows-list">
          {state.data.length === 0 && <p className="text-sm text-muted">{t("wfNoWorkflows")}</p>}
          {state.data.map((w) => (
            <WorkflowCard key={w.key} w={w} onChanged={changed} />
          ))}
          <RecentRuns key={version} />
        </div>
      )}
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <WorkflowsPage />
    </Guard>
  );
}
