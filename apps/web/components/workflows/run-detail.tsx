"use client";

import Link from "next/link";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { TaskLoader } from "@/components/agents/agent-work";
import { IconAlert } from "@/components/icons";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { pick, RunStatusBadge, StepStatusBadge } from "@/components/workflows/shared";
import { useApi } from "@/hooks/use-api";
import { cancelWorkflowRun, getWorkflowRun, retryWorkflowRun, type WorkflowRunDetail, type WorkflowStepView } from "@/lib/api";
import { formatRelative, formatShortDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

// Reading the run is a plain database read (no AI use): quick while it works, slower while it waits.
const FAST_MS = 3000;
const SLOW_MS = 10000;

const text = (v: unknown) => (typeof v === "string" && v.trim() ? v : null);

function StepOutput({ s, onOpenTask }: { s: WorkflowStepView; onOpenTask: () => void }) {
  const { t, lang } = usePrefs();
  const o = s.output ?? {};
  if (s.status === "skipped") return <p className="text-sm text-muted">{t("wfSkipped")}</p>;
  const rows: ReactNode[] = [];
  if (s.type === "agent_task") {
    const body = text(o.answer) ?? text(o.summary);
    if (body) rows.push(<p key="body" className="whitespace-pre-line text-sm" dir="auto">{body}</p>);
    if (s.agent_task)
      rows.push(
        <button key="task" type="button" onClick={onOpenTask} className="justify-self-start text-start text-sm font-semibold text-primary hover:underline" data-testid="step-open-task">
          {t("wfOpenTask")} <bdi className="font-mono text-xs">{s.agent_task.code}</bdi>
        </button>,
      );
  } else if (s.type === "notify") {
    const msg = text(lang === "ar" ? o.message_ar : o.message_en) ?? text(o.message_en);
    if (msg) rows.push(<p key="msg" className="whitespace-pre-line text-sm" dir="auto">{msg}</p>);
    if (typeof o.recipients === "number") rows.push(<p key="n" className="text-xs text-muted">{t("wfSentTo", { n: o.recipients })}</p>);
  } else if (s.type === "finance_check") {
    const report = text(lang === "ar" ? o.report_ar : o.report_en);
    rows.push(<p key="r" className="whitespace-pre-line text-sm" dir="auto" data-testid="step-finance-report">{report || t("wfFinanceNothing")}</p>);
  } else if (s.type === "leads_report") {
    const report = text(lang === "ar" ? o.report_ar : o.report_en);
    rows.push(<p key="r" className="whitespace-pre-line text-sm" dir="auto" data-testid="step-leads-report">{report || "—"}</p>);
  } else if (s.type === "team_leads") {
    const report = text(lang === "ar" ? o.report_ar : o.report_en);
    rows.push(<p key="r" className="whitespace-pre-line text-sm" dir="auto" data-testid="step-team-report">{report || t("wfTeamNothing")}</p>);
  } else if (s.type === "monthly_invoices") {
    const made = Array.isArray(o.created) ? (o.created as string[]) : [];
    rows.push(
      <p key="m" className="text-sm" data-testid="step-monthly-invoices">
        {made.length ? t("wfMonthlyMade", { n: made.length }) : t("wfMonthlyNone")}
        {typeof o.skipped_count === "number" && o.skipped_count > 0 && ` ${t("wfMonthlySkipped", { n: o.skipped_count })}`}
      </p>,
    );
    if (made.length)
      rows.push(
        <ul key="l" className="grid gap-1 text-sm">
          {made.map((x) => <li key={x}><bdi>{x}</bdi></li>)}
        </ul>,
        <Link key="go" href="/invoices" className="justify-self-start text-sm font-semibold text-primary hover:underline">{t("wfMonthlyOpen")}</Link>,
      );
  } else if (s.type === "approval" || s.type === "announce") {
    const content = text(o.content);
    if (content)
      rows.push(
        <div key="c">
          <p className="label">{t("wfMessage")}</p>
          <p className="mt-1 whitespace-pre-line rounded-md bg-surface-2 p-3 text-sm" dir="auto">{content}</p>
        </div>,
      );
    if (s.approval)
      rows.push(
        <Link key="a" href={`/approvals/${s.approval.id}`} className="inline-flex items-center gap-2 justify-self-start text-sm font-semibold text-primary hover:underline" data-testid="step-approval">
          <bdi className="font-mono text-xs">{s.approval.code}</bdi> {t("wfOpenApproval")}
        </Link>,
      );
    if (s.type === "announce" && typeof o.recipients === "number") rows.push(<p key="n" className="text-xs text-muted">{t("wfSentTo", { n: o.recipients })}</p>);
  }
  return rows.length ? <div className="grid gap-2">{rows}</div> : null;
}

function StepCard({ s, onOpenTask }: { s: WorkflowStepView; onOpenTask: () => void }) {
  const { t, td, lang } = usePrefs();
  const max = s.retries + 1;
  return (
    <li className="relative flex gap-3 pb-5 last:pb-0" data-testid="run-step" data-key={s.key} data-status={s.status}>
      <span
        className={`z-10 grid h-7 w-7 shrink-0 place-items-center rounded-full text-xs font-bold tabular-nums ${
          s.status === "succeeded" ? "bg-accent-soft text-accent" : s.status === "failed" ? "bg-danger-soft text-danger" : s.status === "waiting" || s.status === "running" ? "bg-warn-soft text-warn" : "bg-surface-2 text-muted"
        }`}
      >
        {s.position + 1}
      </span>
      <div className="min-w-0 flex-1 rounded-md border border-border p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="flex flex-wrap items-center gap-2 font-semibold">
            {pick(lang, s.title.en, s.title.ar)} <Badge>{td(`wfType_${s.type}`, s.type)}</Badge>
          </p>
          <span className="flex items-center gap-2 text-xs text-muted">
            {s.type === "agent_task" && s.attempts > 1 && <span className="tabular-nums">{t("wfAttempt", { n: s.attempts, max })}</span>}
            {s.finished_at ? <bdi className="tabular-nums">{formatShortDateTime(lang, s.finished_at)}</bdi> : s.started_at && <bdi className="tabular-nums">{formatShortDateTime(lang, s.started_at)}</bdi>}
            <StepStatusBadge status={s.status} />
          </span>
        </div>
        <div className="mt-2">
          <StepOutput s={s} onOpenTask={onOpenTask} />
        </div>
        {s.status === "failed" && s.error_code && (
          <p className="mt-2 text-sm text-danger" data-testid="step-error">
            {td(`wferr_${s.error_code}`, td(`err_${s.error_code}`, s.error_message ?? s.error_code))}
          </p>
        )}
        {s.errors.length > 0 && (
          <details className="mt-2 text-xs text-muted">
            <summary className="cursor-pointer">
              {t("wfAttempts")} ({s.errors.length})
            </summary>
            <ul className="mt-1 grid gap-1">
              {s.errors.map((e, i) => (
                <li key={i}>
                  {e.at && <bdi className="tabular-nums">{formatShortDateTime(lang, e.at)}</bdi>} · {td(`err_${e.code}`, e.message ?? e.code ?? "")}
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </li>
  );
}

export function RunDetail({ runId }: { runId: string }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const load = useCallback(() => getWorkflowRun(runId), [runId]);
  const { state, reload, setData } = useApi(load);
  const [now, setNow] = useState(() => Date.now());
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [task, setTask] = useState<{ agent: string; id: string } | null>(null);
  const canManage = session.can("workflows.manage");

  const status = state.kind === "ready" ? state.data.status : null;
  useEffect(() => {
    if (!status || !["queued", "running", "waiting_retry", "waiting_approval"].includes(status)) return;
    const timer = setTimeout(
      async () => {
        try {
          setData(await getWorkflowRun(runId));
          setNow(Date.now());
        } catch {
          /* keep showing the last answer; the next change of state tries again */
        }
      },
      status === "queued" || status === "running" ? FAST_MS : SLOW_MS,
    );
    return () => clearTimeout(timer);
  }, [state, status, runId, setData]);

  if (state.kind === "loading") return <Skeleton className="h-96 w-full" />;
  if (state.kind === "error") return <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />;
  const r = state.data;
  const active = ["queued", "running", "waiting_retry", "waiting_approval"].includes(r.status);
  const waiting = r.steps.find((s) => s.status === "waiting" && s.approval);

  async function act(fn: (id: string) => Promise<WorkflowRunDetail>) {
    setBusy(true);
    setError(null);
    try {
      setData(await fn(r.id));
      setConfirm(false);
    } catch (err) {
      setError(errorText(err));
      setConfirm(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <p className="mb-2 text-sm">
        <Link href={`/workflows/${r.workflow_key}`} className="text-primary hover:underline">
          {pick(lang, r.workflow_name, r.workflow_name_ar)}
        </Link>
      </p>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-2">
            {t("wfRun")} <bdi className="font-mono">{r.code}</bdi> <RunStatusBadge status={r.status} />
          </span>
        }
        subtitle={
          r.trigger === "schedule" && r.scheduled_for
            ? t("wfTrig_schedule", { when: formatShortDateTime(lang, r.scheduled_for) })
            : t("wfTrig_manual", { name: r.requested_by?.full_name ?? "—" })
        }
        action={
          canManage && (
            <div className="flex flex-wrap gap-2">
              {active && r.status !== "running" && (
                <Button onClick={() => setConfirm(true)} disabled={busy} data-testid="run-cancel">
                  {t("wfCancel")}
                </Button>
              )}
              {r.status === "failed" && (
                <Button variant="primary" onClick={() => void act(retryWorkflowRun)} disabled={busy} data-testid="run-retry">
                  {t("wfRetry")}
                </Button>
              )}
            </div>
          )
        }
      />
      {error && (
        <p role="alert" className="mb-4 text-sm text-danger" data-testid="run-error-action">
          {error}
        </p>
      )}
      {waiting?.approval && r.status === "waiting_approval" && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-md bg-warn-soft px-4 py-3 text-sm text-warn" data-testid="run-waiting-approval">
          <span className="flex items-center gap-2">
            <IconAlert className="h-4 w-4 shrink-0" />
            {t("wfWaitingApproval", { code: waiting.approval.code })}
          </span>
          <Link href={`/approvals/${waiting.approval.id}`} className="font-semibold underline">
            {t("wfOpenApproval")}
          </Link>
        </div>
      )}
      {(r.status === "failed" || r.status === "rejected") && r.error_code && (
        <div className="mb-4 rounded-md bg-danger-soft px-4 py-3 text-sm text-danger" data-testid="run-error">
          <RunError code={r.error_code} message={r.error_message} />
          {r.status === "failed" && canManage && <p className="mt-1 text-xs">{t("wfRetryHint")}</p>}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
        <Card title={t("wfStepsTitle")} action={active ? <span className="text-xs text-muted">{t("wfLive")}</span> : undefined}>
          <ol className="relative grid before:absolute before:inset-y-3 before:start-3.5 before:w-px before:bg-border" data-testid="run-steps">
            {r.steps.map((s) => (
              <StepCard key={s.key} s={s} onOpenTask={() => s.agent_task && setTask({ agent: s.agent_task.agent_key, id: s.agent_task.id })} />
            ))}
          </ol>
        </Card>
        <Card title={t("wfRunInfo")}>
          <dl className="grid gap-3 text-sm">
            <Info label={t("wfCreated")} iso={r.created_at} now={now} />
            {r.started_at && <Info label={t("wfStarted")} iso={r.started_at} now={now} />}
            {r.finished_at && <Info label={t("wfFinished")} iso={r.finished_at} now={now} />}
            {r.status === "waiting_retry" && r.next_attempt_at && <Info label={t("wfNextAttempt")} iso={r.next_attempt_at} now={now} />}
          </dl>
        </Card>
      </div>

      <ConfirmDialog
        open={confirm}
        title={t("wfCancel")}
        message={t("wfCancelConfirm")}
        confirmLabel={t("wfCancel")}
        danger
        busy={busy}
        onConfirm={() => void act(cancelWorkflowRun)}
        onClose={() => setConfirm(false)}
      />
      <Dialog title={t("awTask")} open={task !== null} onClose={() => setTask(null)} testId="task-dialog" wide>
        {task && <TaskLoader key={task.id} agentKey={task.agent} id={task.id} />}
      </Dialog>
    </>
  );
}

function RunError({ code, message }: { code: string; message: string | null }) {
  const { td } = usePrefs();
  // A run stopped at an approval has its own wording (wferr_); other codes share the app-wide err_ labels.
  return <p className="font-semibold">{td(`wferr_${code}`, td(`err_${code}`, message ?? code))}</p>;
}

function Info({ label, iso, now }: { label: string; iso: string; now: number }) {
  const { lang } = usePrefs();
  return (
    <div>
      <dt className="label">{label}</dt>
      <dd className="mt-0.5 tabular-nums">
        <bdi>
          {formatShortDateTime(lang, iso)} <span className="text-muted">({formatRelative(lang, iso, now)})</span>
        </bdi>
      </dd>
    </div>
  );
}
