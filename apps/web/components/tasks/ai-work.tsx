"use client";

/** Phase 12.1: the AI employee on a task — give it, ask for an output, review it (approve / changes / reject). */
import { useCallback, useEffect, useState } from "react";
import { Markdown } from "@/components/markdown";
import { deptName, StagesPanel } from "@/components/tasks/stages";
import { Badge, Button, Card, Field, inputClass, Skeleton, useApiErrorText } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  type AgentBrief,
  getTaskOutputs,
  type OutputStatus,
  requestTaskOutput,
  reviewTaskOutput,
  setTaskAgent,
  type TaskDetail,
  type TaskOutputVersion,
} from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

export const outputTone = (s: OutputStatus) =>
  (s === "approved" ? "accent" : s === "ready" ? "primary" : s === "failed" || s === "rejected" ? "danger" : s === "changes_requested" ? "warn" : "neutral") as
    | "accent"
    | "primary"
    | "danger"
    | "warn"
    | "neutral";

export function OutputBadge({ status }: { status: OutputStatus }) {
  const { td } = usePrefs();
  return <Badge tone={outputTone(status)}>{td(`out_${status}`, status)}</Badge>;
}

function agentName(a: AgentBrief | { name: string; name_ar: string | null }, lang: string) {
  return (lang === "ar" && a.name_ar) || a.name;
}

function Lines({ title, items, testId }: { title: string; items: string[]; testId?: string }) {
  if (!items.length) return null;
  return (
    <div data-testid={testId}>
      <p className="label mb-1">{title}</p>
      <ul className="grid list-disc gap-1 ps-5 text-sm">
        {items.map((x, i) => (
          <li key={i} dir="auto">{x}</li>
        ))}
      </ul>
    </div>
  );
}

function CodeBlock({ d }: { d: NonNullable<TaskOutputVersion["report"]>["code_drafts"][number] }) {
  const { t } = usePrefs();
  const [copied, setCopied] = useState(false);
  return (
    <div className="grid gap-1">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span>
          <span className="font-semibold" dir="auto">{d.title || d.language}</span>
          {d.where && <span className="text-muted"> · <bdi dir="auto">{d.where}</bdi></span>}
        </span>
        <Button onClick={() => void navigator.clipboard?.writeText(d.code).then(() => setCopied(true), () => undefined)}>{copied ? t("onCopied") : t("woCopy")}</Button>
      </div>
      <pre dir="ltr" className="max-h-96 overflow-auto rounded-md border border-border bg-surface-2 p-3 font-mono text-xs leading-relaxed">{d.code}</pre>
      {d.how_to_test && <p className="text-xs text-muted" dir="auto">{t("woHowToTest")}: {d.how_to_test}</p>}
    </div>
  );
}

function OutputView({ o }: { o: TaskOutputVersion }) {
  const { t, td, lang } = usePrefs();
  const r = o.report;
  return (
    <div className="grid gap-4" data-testid="output-view">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <OutputBadge status={o.status} />
        <span className="text-muted">
          {t("woVersion", { n: o.version })}
          {o.agent && <> · {agentName(o.agent, lang)}</>}
          {o.stage && <> · <span data-testid="output-stage">{t("stOfOutput", { n: o.stage.position + 1, title: (lang === "ar" && o.stage.title_ar) || o.stage.title })}</span></>}
          {o.finished_at && <> · <bdi>{formatDateTime(lang, o.finished_at)}</bdi></>}
        </span>
      </div>
      {o.instructions && (
        <p className="border-s-2 border-warn ps-3 text-sm" dir="auto">
          <span className="label block">{t("woYourNote")}</span>
          {o.instructions}
        </p>
      )}
      {o.status === "failed" && <p className="text-sm text-danger" role="alert">{td(`err_${o.error_code}`, o.error_message || t("errGeneric"))}</p>}
      {r && (
        <>
          <p className="font-semibold" dir="auto" data-testid="output-summary">{r.summary}</p>
          {r.deliverable && (
            <div className="border border-border p-3">
              <p className="label mb-2">{td(`wtype_${r.deliverable_type}`, r.deliverable_type)}</p>
              <Markdown text={r.deliverable} testId="output-deliverable" />
            </div>
          )}
          {r.code_drafts.length > 0 && (
            <div className="grid gap-3" data-testid="output-code">
              <p className="label">{t("woCode")}</p>
              {r.code_drafts.map((d, i) => <CodeBlock key={i} d={d} />)}
            </div>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            <Lines title={t("woQuestions")} items={r.questions} testId="output-questions" />
            <Lines title={t("woAssumptions")} items={r.assumptions} />
            <Lines title={t("woNextSteps")} items={r.next_steps} />
            <Lines title={t("woRisks")} items={r.risks} />
            <Lines title={t("woMissing")} items={r.missing_data} />
          </div>
          {o.checks && (o.checks.risky_code.length > 0 || o.checks.unknown_refs.length > 0) && (
            <div className="bg-warn-soft p-3 text-sm" role="note">
              {o.checks.risky_code.length > 0 && <p>{t("woRisky", { items: o.checks.risky_code.map((x) => `${x.title}: ${x.patterns.join(", ")}`).join(" · ") })}</p>}
              {o.checks.unknown_refs.length > 0 && <p>{t("woUnknownRefs", { items: o.checks.unknown_refs.join(", ") })}</p>}
            </div>
          )}
        </>
      )}
      {o.review_note && (
        <p className="text-sm" dir="auto">
          <span className="label block">{t("woCeoNote")}</span>
          {o.review_note}
        </p>
      )}
      {o.run && (
        <p className="text-xs text-muted" dir="ltr">
          {o.run.code}
          {o.run.model && ` · ${o.run.model}`}
          {o.run.tokens != null && ` · ${o.run.tokens} tokens`}
          {o.run.seconds != null && ` · ${o.run.seconds}s`}
        </p>
      )}
    </div>
  );
}

export function AiWorkCard({ task, onTaskChanged }: { task: TaskDetail; onTaskChanged: (t?: TaskDetail) => void }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const canManage = session.can("tasks.manage");
  const canRun = session.can("agents.run");
  const canDecide = session.can("approvals.decide");
  const load = useCallback(() => getTaskOutputs(task.id), [task.id]);
  const { state, reload, setData } = useApi(load);
  const [pick, setPick] = useState("");
  const [note, setNote] = useState("");
  const [mode, setMode] = useState<"changes" | null>(null);
  const [closeTask, setCloseTask] = useState<boolean | null>(null);
  const [startNext, setStartNext] = useState(true);
  const [extra, setExtra] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [shown, setShown] = useState<string | null>(null);

  const latest = state.kind === "ready" ? state.data.outputs[0] : undefined;
  const working = latest?.status === "queued" || latest?.status === "running";
  useEffect(() => {
    if (!working) return;
    const id = window.setInterval(() => void reload(), 4000);
    return () => window.clearInterval(id);
  }, [working, reload]);
  const [wasWorking, setWasWorking] = useState(false);
  if (working !== wasWorking) {
    setWasWorking(working);
    if (!working && wasWorking) onTaskChanged();
  }

  async function act(f: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await f();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (state.kind === "loading") return <Card title={t("woTitle")}><Skeleton className="h-24 w-full" /></Card>;
  if (state.kind === "error") return <Card title={t("woTitle")}><p className="text-sm text-danger">{state.message}</p></Card>;
  const v = state.data;
  const chosen = pick || v.agent?.id || v.suggestion?.agent.id || "";
  const done = task.status === "done";
  const older = v.outputs.slice(1);
  const view = shown ? v.outputs.find((o) => o.id === shown) ?? latest : latest;
  // Phase 12.4: approving the current stage's output hands the task to the next department
  const cur = v.stages?.stages.find((s) => s.status === "active");
  const forStage = Boolean(cur && latest?.stage?.id === cur.id);
  const next = forStage && cur ? v.stages?.stages.find((s) => s.position > cur.position && s.status === "waiting") : undefined;
  const lastStage = forStage && !next;
  const close = closeTask ?? lastStage;

  return (
    <Card title={t("woTitle")} id="ai-work-title">
      <div className="grid gap-4" data-testid="ai-work">
        <p className="-mt-2 text-xs text-muted">{t("woHint")}</p>
        <StagesPanel
          task={task}
          view={v.stages}
          working={working}
          busy={busy}
          act={act}
          setData={(x) => {
            setData(x);
            onTaskChanged();
          }}
        />
        {/* who works on it */}
        <div className="flex flex-wrap items-end gap-2">
          {v.agent && !canManage && <p className="text-sm">{agentName(v.agent, lang)}</p>}
          {canManage && (
            <Field label={t("woAgent")}>
              <select value={chosen} onChange={(e) => setPick(e.target.value)} className={inputClass} data-testid="ai-agent-select" disabled={working}>
                <option value="">{t("woNoAgent")}</option>
                {v.available.map((a) => (
                  <option key={a.id} value={a.id}>
                    {agentName(a, lang)}
                    {v.suggestion?.agent.id === a.id ? ` — ${t("woSuggested")}` : ""}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {canManage && chosen !== (v.agent?.id ?? "") && (
            <Button
              variant="primary"
              disabled={busy || working}
              onClick={() => void act(async () => { onTaskChanged(await setTaskAgent(task.id, chosen || null)); setPick(""); await reload(); })}
              data-testid="ai-agent-save"
            >
              {chosen ? t("woGive") : t("woTakeBack")}
            </Button>
          )}
        </div>
        {!v.agent && v.suggestion && (
          <p className="text-xs text-muted" data-testid="ai-suggestion">
            {t("woSuggestion", { name: agentName(v.suggestion.agent, lang) })}
            {v.suggestion.because && <> ({t("woBecause", { word: v.suggestion.because })})</>}
          </p>
        )}
        {/* ask for an output */}
        {v.agent && canRun && !done && !working && latest?.status !== "ready" && (
          <div className="grid gap-2 border-t border-border pt-3">
            <Field label={t("woExtra")}>
              <textarea dir="auto" rows={2} maxLength={3000} value={extra} onChange={(e) => setExtra(e.target.value)} className={`${inputClass} !h-auto py-2`} placeholder={t("woExtraPlaceholder")} data-testid="ai-extra" />
            </Field>
            <div>
              <Button variant="primary" disabled={busy} onClick={() => void act(async () => { setData(await requestTaskOutput(task.id, extra.trim())); setExtra(""); onTaskChanged(); })} data-testid="ai-request">
                {latest ? t("woRequestAgain") : t("woRequest", { name: agentName(v.agent, lang) })}
              </Button>
            </div>
          </div>
        )}
        {working && (
          <p className="flex items-center gap-2 text-sm" role="status" data-testid="ai-working">
            <span className="h-2 w-2 animate-pulse rounded-full bg-primary" />
            {latest?.status === "queued" ? t("woQueued") : t("woRunning", { name: latest?.agent ? agentName(latest.agent, lang) : "" })}
          </p>
        )}
        {view && view.status !== "queued" && view.status !== "running" && <OutputView o={view} />}
        {/* review */}
        {latest?.status === "ready" && view?.id === latest.id && canDecide && (
          <div className="grid gap-3 border-t border-border pt-3" data-testid="ai-review">
            {mode === "changes" ? (
              <>
                <Field label={t("woChangesNote")}>
                  <textarea dir="auto" rows={3} maxLength={3000} value={note} onChange={(e) => setNote(e.target.value)} className={`${inputClass} !h-auto py-2`} data-testid="ai-note" />
                </Field>
                <div className="flex flex-wrap gap-2">
                  <Button variant="primary" disabled={busy || !note.trim()} onClick={() => void act(async () => { setData(await reviewTaskOutput(task.id, latest.id, { decision: "changes", note: note.trim() })); setNote(""); setMode(null); })} data-testid="ai-send-changes">
                    {t("woSendBack")}
                  </Button>
                  <Button onClick={() => setMode(null)}>{t("cancel")}</Button>
                </div>
              </>
            ) : (
              <>
                {next ? (
                  <>
                    <p className="text-sm" data-testid="ai-handoff">{t("stHandHint", { dept: deptName(next.department, lang) })}</p>
                    {canRun && (
                      <label className="flex items-start gap-2 text-sm">
                        <input type="checkbox" className="mt-1" checked={startNext} onChange={(e) => setStartNext(e.target.checked)} data-testid="ai-start-next" />
                        <span>
                          {t("stStartNext", { dept: deptName(next.department, lang) })}
                          <span className="block text-xs text-muted">{t("stTokens")}</span>
                        </span>
                      </label>
                    )}
                  </>
                ) : (
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={close} onChange={(e) => setCloseTask(e.target.checked)} data-testid="ai-close-task" />
                    {lastStage ? t("stCloseLast") : t("woCloseTask")}
                  </label>
                )}
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="primary"
                    disabled={busy}
                    onClick={() =>
                      void act(async () => {
                        setData(await reviewTaskOutput(task.id, latest.id, next ? { decision: "approve", start_next: canRun && startNext } : { decision: "approve", close_task: close }));
                        setCloseTask(null);
                        onTaskChanged();
                      })
                    }
                    data-testid="ai-approve"
                  >
                    {next ? t("stApproveHand", { dept: deptName(next.department, lang) }) : t("woApprove")}
                  </Button>
                  <Button disabled={busy} onClick={() => setMode("changes")} data-testid="ai-changes">{t("woChanges")}</Button>
                  <Button className="text-danger" disabled={busy} onClick={() => void act(async () => { setData(await reviewTaskOutput(task.id, latest.id, { decision: "reject" })); })} data-testid="ai-reject">
                    {t("woReject")}
                  </Button>
                </div>
              </>
            )}
          </div>
        )}
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        {older.length > 0 && (
          <div className="border-t border-border pt-3">
            <p className="label mb-2">{t("woVersions")}</p>
            <ul className="flex flex-wrap gap-2 text-sm" data-testid="ai-versions">
              {v.outputs.map((o) => (
                <li key={o.id}>
                  <button type="button" onClick={() => setShown(o.id === latest?.id ? null : o.id)} className={`flex items-center gap-1 rounded-md border px-2 py-1 ${view?.id === o.id ? "border-primary" : "border-border"}`}>
                    v{o.version} <OutputBadge status={o.status} />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}
