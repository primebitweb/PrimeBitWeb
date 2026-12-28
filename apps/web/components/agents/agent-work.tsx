"use client";

import Link from "next/link";
import { type FormEvent, type ReactNode, useCallback, useState } from "react";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, inputClass, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  addAgentNote,
  type AgentDetail,
  type AgentMemoryItem,
  type AgentRuntime,
  type AgentTaskDetail,
  type AgentTaskKind,
  deleteAgentMemory,
  getAgentMemory,
  getAgentTask,
  listAgentTasks,
  runAgentTask,
  updateAgent,
} from "@/lib/api";
import { formatDateTime, formatNumber, formatShortDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const REF_RE = /\b(?:TSK|PRJ|APR)-\d{4,}\b/;

function Section({ title, children, testId }: { title: string; children: ReactNode; testId?: string }) {
  return (
    <section className="grid gap-2" data-testid={testId}>
      <h3 className="label">{title}</h3>
      {children}
    </section>
  );
}

/** A task code from the report; marked when the runtime did not find it in the data it gave the model. */
function Ref({ code, unknown }: { code: string | null; unknown: Set<string> }) {
  const { t } = usePrefs();
  if (!code || !REF_RE.test(code)) return null;
  const bad = unknown.has(code);
  return (
    <>
      {" "}
      <bdi
      dir="ltr"
      className={`inline-block border px-1 font-mono text-[11px] ${bad ? "border-danger text-danger" : "border-border text-muted"}`}
      title={bad ? t("rpUnknownBadge") : undefined}
      data-testid={bad ? "ref-unknown" : "ref-ok"}
    >
      {code}
      {bad && " ⚠"}
      </bdi>
    </>
  );
}

/** The structured report and how it was checked. */
export function TaskReport({ task }: { task: AgentTaskDetail }) {
  const { t, td, lang } = usePrefs();
  const n = (v: number) => formatNumber(lang, v);
  const r = task.report;
  const unknown = new Set(task.checks.unknown_refs ?? []);
  const meta = [
    task.model_used && <bdi key="m" dir="ltr" className="font-mono">{task.model_used}</bdi>,
    task.latency_ms !== null && <bdi key="t">{t("aiMs", { n: n(task.latency_ms) })}</bdi>,
    task.total_tokens !== null && <bdi key="k">{t("aiTokensN", { n: n(task.total_tokens) })}</bdi>,
  ].filter(Boolean);

  return (
    <div className="grid gap-5" data-testid="task-report">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <bdi className="font-mono">{task.code}</bdi>
        <span>·</span>
        <span>{td(`kind_${task.kind}`, task.kind)}</span>
        <span>·</span>
        <bdi className="tabular-nums">{formatDateTime(lang, task.finished_at ?? task.started_at)}</bdi>
        {meta.length > 0 && <span>·</span>}
        {meta.map((m, i) => (
          <span key={i}>
            {i > 0 && " · "}
            {m}
          </span>
        ))}
      </div>
      {task.input_text && (
        <p className="border-s-2 border-border ps-3 text-sm text-muted" dir="auto">
          {task.input_text}
        </p>
      )}

      {task.status === "failed" && (
        <div role="alert" className="border border-danger bg-danger-soft p-4 text-sm" data-testid="task-failed">
          <p className="font-semibold text-danger">{t("rpFailed")}</p>
          <p className="mt-1">{td(`err_${task.error_code}`, task.error_message ?? task.error_code ?? "")}</p>
        </div>
      )}

      {r && (
        <>
          {r.answer && (
            <Section title={t("rpAnswer")} testId="report-answer">
              <p className="whitespace-pre-line text-sm leading-relaxed" dir="auto">{r.answer}</p>
            </Section>
          )}
          <Section title={t("rpSummary")} testId="report-summary">
            <p className="whitespace-pre-line text-sm leading-relaxed" dir="auto">{r.summary}</p>
          </Section>
          {r.priorities.length > 0 && (
            <Section title={t("rpPriorities")} testId="report-priorities">
              <ol className="grid list-decimal gap-2 ps-5 text-sm">
                {r.priorities.map((p, i) => (
                  <li key={i} dir="auto">
                    <span className="font-semibold">{p.title}</span>
                    <Ref code={p.ref} unknown={unknown} />
                    {(p.why || p.owner) && (
                      <span className="block text-xs text-muted">
                        {p.why}
                        {p.why && p.owner && " · "}
                        {p.owner}
                      </span>
                    )}
                  </li>
                ))}
              </ol>
            </Section>
          )}
          {r.deadlines.length > 0 && (
            <Section title={t("rpDeadlines")} testId="report-deadlines">
              <ul className="grid gap-1.5 text-sm">
                {r.deadlines.map((d, i) => (
                  <li key={i} className="flex flex-wrap items-center gap-2" dir="auto">
                    <Badge tone={d.state === "overdue" ? "danger" : d.state === "today" ? "warn" : "neutral"}>{td(`dstate_${d.state}`, d.state)}</Badge>
                    <span>{d.title}</span>
                    <Ref code={d.ref} unknown={unknown} />
                    {(d.due || d.owner) && (
                      <span className="text-xs text-muted">
                        <bdi>{d.due}</bdi>
                        {d.due && d.owner && " · "}
                        {d.owner}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {r.escalations.length > 0 && (
            <Section title={t("rpEscalations")} testId="report-escalations">
              <ul className="grid gap-3">
                {r.escalations.map((e, i) => (
                  <li key={i} className={`border-s-2 ps-3 text-sm ${e.urgency === "high" ? "border-danger" : e.urgency === "medium" ? "border-warn" : "border-border"}`} dir="auto">
                    <p className="flex flex-wrap items-center gap-2 font-semibold">
                      {e.decision}
                      <Badge tone={e.urgency === "high" ? "danger" : e.urgency === "medium" ? "warn" : "neutral"}>{td(`urgency_${e.urgency}`, e.urgency)}</Badge>
                    </p>
                    {e.options.length > 0 && (
                      <p className="mt-1 text-xs text-muted">
                        {t("rpOptions")}: {e.options.join(" · ")}
                      </p>
                    )}
                    {e.recommendation && (
                      <p className="mt-1 text-xs">
                        <span className="text-muted">{t("rpRecommendation")}:</span> {e.recommendation}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {r.risks.length > 0 && (
            <Section title={t("rpRisks")}>
              <ul className="grid list-disc gap-1 ps-5 text-sm">{r.risks.map((x, i) => <li key={i} dir="auto">{x}</li>)}</ul>
            </Section>
          )}
          {r.missing_data.length > 0 && (
            <Section title={t("rpMissing")}>
              <ul className="grid list-disc gap-1 ps-5 text-sm text-muted">{r.missing_data.map((x, i) => <li key={i} dir="auto">{x}</li>)}</ul>
            </Section>
          )}
        </>
      )}

      <Checks task={task} />
    </div>
  );
}

function Checks({ task }: { task: AgentTaskDetail }) {
  const { t, td, lang } = usePrefs();
  const n = (v: number) => formatNumber(lang, v);
  const c = task.checks;
  const unknown = c.unknown_refs ?? [];
  return (
    <section className="grid gap-3 border-t border-border pt-4 text-sm" data-testid="report-checks">
      <h3 className="label">{t("rpChecks")}</h3>
      {task.report && (
        <p className={unknown.length ? "text-danger" : "text-accent"} data-testid="checks-refs">
          {unknown.length
            ? t("rpUnknownRefs", { refs: unknown.join("، ") })
            : `✓ ${t("rpRefsOk", { n: n((c.refs_checked ?? []).length) })}`}
        </p>
      )}
      <div>
        <p className="text-xs text-muted">{t("rpTools")}</p>
        <ul className="mt-1 flex flex-wrap gap-1.5" data-testid="checks-tools">
          {task.tools.map((x) => (
            <li key={x.key}>
              <Badge tone={x.ok ? "accent" : x.permitted ? "danger" : "warn"}>
                {td(`tool_${x.key}`, x.key)}
                {!x.ok && ` — ${x.permitted ? t("rpToolFailed") : t("rpToolNotPermitted")}`}
              </Badge>
            </li>
          ))}
        </ul>
      </div>
      {task.approval_requests.length > 0 && (
        <div data-testid="checks-approvals">
          <p className="text-xs text-muted">{t("rpApprovals")}</p>
          <ul className="mt-1 grid gap-1">
            {task.approval_requests.map((a) => (
              <li key={a.id}>
                <Link href={`/approvals/${a.id}`} className="font-semibold text-primary hover:underline">
                  <bdi className="font-mono">{a.code}</bdi> {a.title}
                </Link>{" "}
                <span className="text-xs text-muted">({td(`astatus_${a.status}`, a.status)})</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {(c.dropped_actions ?? []).length > 0 && (
        <div data-testid="checks-dropped">
          <p className="text-xs text-muted">{t("rpDropped")}</p>
          <ul className="mt-1 grid gap-1 text-xs">
            {(c.dropped_actions ?? []).map((d, i) => (
              <li key={i} dir="auto">
                {td(`perm_${d.action}`, d.action)}: {d.title} — <span className="text-muted">{td(`drop_${d.reason}`, d.reason)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-xs text-muted">{t("rpNothingExecuted")}</p>
    </section>
  );
}

/** Give the employee a task, see the result, browse earlier tasks. */
export function AgentWork({ agent, runtime, onRan }: { agent: AgentDetail; runtime: AgentRuntime; onRan: () => void }) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const errorMessage = useErrorMessage();
  const name = lang === "ar" ? agent.name_ar ?? agent.name : agent.name;
  const [running, setRunning] = useState<AgentTaskKind | null>(null);
  const [question, setQuestion] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState<AgentTaskDetail | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const load = useCallback(() => {
    void version;
    return listAgentTasks(agent.key, 0, 10);
  }, [agent.key, version]);
  const { state } = useApi(load);
  const n = (v: number) => formatNumber(lang, v);
  const m = runtime.metrics;

  const blocked = !runtime.provider_configured ? t("awNoProvider") : agent.status !== "active" ? t("awNotActive", { name }) : null;

  async function go(kind: AgentTaskKind) {
    setRunning(kind);
    setError(null);
    try {
      const task = await runAgentTask(agent.key, kind, kind === "question" ? question.trim() : undefined);
      setCurrent(task);
      if (kind === "question" && task.status === "succeeded") setQuestion("");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setRunning(null);
      setVersion((v) => v + 1);
      onRan();
    }
  }

  return (
    <Card title={t("awTitle", { name })} id="work-title">
      <div data-testid="agent-work">
        {blocked ? (
          <p className="border border-dashed border-border p-3 text-sm text-muted" data-testid="work-blocked">
            {blocked}
          </p>
        ) : (
          <div className="grid gap-3">
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" disabled={running !== null} onClick={() => void go("daily_brief")} data-testid="run-daily">
                {t("kind_daily_brief")}
              </Button>
              <Button disabled={running !== null} onClick={() => void go("weekly_report")} data-testid="run-weekly">
                {t("kind_weekly_report")}
              </Button>
            </div>
            <form
              className="flex flex-col gap-2 sm:flex-row"
              onSubmit={(e: FormEvent) => {
                e.preventDefault();
                if (question.trim()) void go("question");
              }}
            >
              <label className="sr-only" htmlFor="agent-question">{t("awQuestion")}</label>
              <textarea id="agent-question" name="question" dir="auto" rows={2} maxLength={2000} value={question} onChange={(e) => setQuestion(e.target.value)}
                placeholder={t("awQuestionPh")} className={`${inputClass} h-auto min-w-0 flex-1 py-2`} data-testid="question-input" />
              <Button type="submit" disabled={running !== null || !question.trim()} data-testid="run-question">
                {t("awAsk")}
              </Button>
            </form>
            {running && (
              <p role="status" className="flex items-center gap-2 text-sm text-muted" data-testid="work-running">
                <span className="h-2 w-2 animate-pulse rounded-full bg-primary" aria-hidden />
                {t("awWorking", { name })}
              </p>
            )}
            {error && (
              <p role="alert" className="text-sm text-danger" data-testid="work-error">
                {error}
              </p>
            )}
          </div>
        )}

        {current && (
          <div className="mt-5 border-t border-border pt-5">
            <TaskReport task={current} />
          </div>
        )}

        <div className="mt-6 border-t border-border pt-4">
          <p className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="label">{t("awHistory")}</span>
            <span className="text-xs text-muted tabular-nums" data-testid="work-metrics">
              {t("awMetrics", { n: n(m.tasks_30d), ok: n(m.succeeded_30d), s: m.avg_latency_ms !== null ? t("aiMs", { n: n(m.avg_latency_ms) }) : "—", tokens: n(m.tokens_30d) })}
            </span>
          </p>
          {state.kind === "loading" && <Skeleton className="mt-2 h-20 w-full" />}
          {state.kind === "error" && <ErrorBox message={errorMessage(state)} />}
          {state.kind === "ready" && state.data.items.length === 0 && <p className="mt-2 text-sm text-muted">{t("awNoTasks")}</p>}
          {state.kind === "ready" && state.data.items.length > 0 && (
            <ul className="mt-2 divide-y divide-border border-y border-border" data-testid="task-history">
              {state.data.items.map((x) => (
                <li key={x.id}>
                  <button type="button" onClick={() => setOpen(x.id)} className="flex w-full flex-wrap items-center justify-between gap-2 py-2.5 text-start hover:bg-surface-2"
                    data-testid="task-row" data-status={x.status}>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold">
                        {td(`kind_${x.kind}`, x.kind)} <bdi className="font-mono text-xs font-normal text-muted">{x.code}</bdi>
                      </span>
                      <span className="block truncate text-xs text-muted" dir="auto">
                        {x.status === "failed" ? td(`err_${x.error_code}`, x.error_code ?? "") : x.input_text ?? x.summary}
                      </span>
                    </span>
                    <span className="flex items-center gap-2 text-xs text-muted">
                      <bdi className="tabular-nums">{formatShortDateTime(lang, x.started_at)}</bdi>
                      {x.unknown_refs > 0 && <Badge tone="warn">⚠ {n(x.unknown_refs)}</Badge>}
                      <Badge tone={x.status === "succeeded" ? "accent" : x.status === "failed" ? "danger" : "neutral"}>{td(`tstatus_${x.status}`, x.status)}</Badge>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <Dialog title={t("awTask")} open={open !== null} onClose={() => setOpen(null)} testId="task-dialog" wide>
        {open && <TaskLoader key={open} agentKey={agent.key} id={open} />}
      </Dialog>
    </Card>
  );
}

export function TaskLoader({ agentKey, id }: { agentKey: string; id: string }) {
  const errorMessage = useErrorMessage();
  const load = useCallback(() => getAgentTask(agentKey, id), [agentKey, id]);
  const { state } = useApi(load);
  if (state.kind === "loading") return <Skeleton className="h-60 w-full" />;
  if (state.kind === "error") return <ErrorBox message={errorMessage(state)} />;
  return <TaskReport task={state.data} />;
}

/** Memory: notes from people (read before every task) and the employee's recent report summaries. */
export function AgentMemoryCard({ agent, onChanged }: { agent: AgentDetail; onChanged: (a: AgentDetail) => void }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const errorMessage = useErrorMessage();
  const canManage = session.can("agents.manage");
  const load = useCallback(() => getAgentMemory(agent.key), [agent.key]);
  const { state, reload, setData } = useApi(load);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [forget, setForget] = useState<AgentMemoryItem | null>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!note.trim() || state.kind !== "ready") return;
    setBusy(true);
    setError(null);
    try {
      const m = await addAgentNote(agent.key, note.trim());
      setData({ ...state.data, notes: [m, ...state.data.notes] });
      setNote("");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function toggle(enabled: boolean) {
    setBusy(true);
    setError(null);
    try {
      onChanged(await updateAgent(agent.key, { memory_enabled: enabled }));
      void reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove(m: AgentMemoryItem) {
    setBusy(true);
    try {
      await deleteAgentMemory(agent.key, m.id);
      setForget(null);
      void reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title={t("mmTitle")}
      id="memory-title"
      action={
        state.kind === "ready" && (
          <span className="flex items-center gap-2">
            <Badge tone={state.data.enabled ? "accent" : "neutral"}>{state.data.enabled ? t("mmEnabled") : t("mmDisabled")}</Badge>
            {canManage && (
              <Button onClick={() => void toggle(!state.data.enabled)} disabled={busy} data-testid="memory-toggle">
                {state.data.enabled ? t("mmTurnOff") : t("mmTurnOn")}
              </Button>
            )}
          </span>
        )
      }
    >
      <div data-testid="agent-memory">
        <p className="text-xs text-muted">{t("mmHint")}</p>
        {state.kind === "loading" && <Skeleton className="mt-3 h-24 w-full" />}
        {state.kind === "error" && <ErrorBox message={errorMessage(state)} />}
        {state.kind === "ready" && (
          <div className="mt-4 grid gap-5">
            <div>
              <p className="label">{t("mmNotes")}</p>
              {canManage && (
                <form className="mt-2 flex flex-col gap-2 sm:flex-row" onSubmit={(e) => void add(e)}>
                  <label className="sr-only" htmlFor="memory-note">{t("mmAdd")}</label>
                  <input id="memory-note" name="note" dir="auto" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("mmNotePh")}
                    className={`${inputClass} min-w-0 flex-1`} data-testid="memory-input" />
                  <Button type="submit" disabled={busy || !note.trim()} data-testid="memory-add">
                    {t("mmAdd")}
                  </Button>
                </form>
              )}
              {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
              {state.data.notes.length === 0 ? (
                <p className="mt-2 text-sm text-muted">{t("mmNoNotes")}</p>
              ) : (
                <ul className="mt-2 grid gap-1.5" data-testid="memory-notes">
                  {state.data.notes.map((m) => (
                    <MemoryRow key={m.id} m={m} canManage={canManage} onForget={() => setForget(m)} />
                  ))}
                </ul>
              )}
            </div>
            <div>
              <p className="label">{t("mmReports")}</p>
              {state.data.reports.length === 0 ? (
                <p className="mt-2 text-sm text-muted">—</p>
              ) : (
                <ul className="mt-2 grid gap-1.5" data-testid="memory-reports">
                  {state.data.reports.map((m) => (
                    <MemoryRow key={m.id} m={m} canManage={canManage} onForget={() => setForget(m)} extra={m.expires_at ? t("mmExpires", { date: formatShortDateTime(lang, m.expires_at) }) : undefined} />
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </div>
      <ConfirmDialog open={forget !== null} title={t("mmForget")} message={forget?.content ?? ""} confirmLabel={t("mmForget")} busy={busy} danger
        onConfirm={() => forget && void remove(forget)} onClose={() => setForget(null)} />
    </Card>
  );
}

function MemoryRow({ m, canManage, onForget, extra }: { m: AgentMemoryItem; canManage: boolean; onForget: () => void; extra?: string }) {
  const { t } = usePrefs();
  return (
    <li className="flex items-start justify-between gap-3 border border-border bg-surface-2 px-3 py-2 text-sm">
      <span className="min-w-0" dir="auto">
        {m.content}
        {extra && <span className="block text-xs text-muted">{extra}</span>}
      </span>
      {canManage && (
        <button type="button" onClick={onForget} className="shrink-0 text-xs font-semibold text-danger hover:underline" data-testid="memory-forget">
          {t("mmForget")}
        </button>
      )}
    </li>
  );
}

/** Which read-only tools the employee has, and whether its permissions allow each one. */
export function AgentToolsCard({ agent, runtime, onChanged }: { agent: AgentDetail; runtime: AgentRuntime; onChanged: (a: AgentDetail) => void }) {
  const { t, td } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const canManage = session.can("agents.manage");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function toggle(key: string, on: boolean) {
    setBusy(true);
    setError(null);
    try {
      const tools = on ? [...agent.tools, key] : agent.tools.filter((x) => x !== key);
      onChanged(await updateAgent(agent.key, { tools }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("agTools")} id="tools-title">
      <p className="text-xs text-muted">{t("agToolsHint")}</p>
      <ul className="mt-3 grid gap-2" data-testid="agent-tools">
        {runtime.tools.map((x) => {
          const assigned = agent.tools.includes(x.key);
          return (
            <li key={x.key} className="flex items-start gap-2 text-sm">
              <input id={`tool-${x.key}`} type="checkbox" className="mt-1" checked={assigned} disabled={!canManage || busy}
                onChange={(e) => void toggle(x.key, e.target.checked)} data-testid={`tool-${x.key}`} />
              <label htmlFor={`tool-${x.key}`} className="min-w-0">
                <span className="font-semibold">{td(`tool_${x.key}`, x.key)}</span>
                <span className={`block text-xs ${assigned && !x.permitted ? "text-warn" : "text-muted"}`}>
                  {t("agToolNeeds", { perm: td(`perm_${x.permission}`, x.permission) })}
                  {assigned && !x.permitted && ` — ${t("rpToolNotPermitted")}`}
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
    </Card>
  );
}

/** The model it uses: the company model unless it has its own. */
export function AgentModel({ agent, runtime, onChanged }: { agent: AgentDetail; runtime: AgentRuntime; onChanged: (a: AgentDetail) => void }) {
  const { t } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState(agent.model_name ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onChanged(await updateAgent(agent.key, { model_name: value.trim() || null }));
      setOpen(false);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <dt className="label">{t("agModel")}</dt>
      <dd className="mt-1 flex flex-wrap items-center gap-2" data-testid="agent-model">
        {!runtime.provider_configured ? (
          <span className="text-muted">{t("agModelNoProvider")}</span>
        ) : runtime.model_source === "agent" ? (
          <span>
            {t("agModelOwn")}: <bdi dir="ltr" className="font-mono text-xs">{runtime.model}</bdi>
          </span>
        ) : (
          <span>{t("agModelCompany", { model: runtime.model ?? "—" })}</span>
        )}
        {session.can("agents.manage") && runtime.provider_configured && (
          <button type="button" onClick={() => setOpen(true)} className="text-xs font-semibold text-primary hover:underline" data-testid="agent-model-change">
            {t("agModelChange")}
          </button>
        )}
      </dd>
      <Dialog title={t("agModel")} open={open} onClose={() => setOpen(false)} testId="agent-model-dialog">
        <form className="grid gap-3" onSubmit={(e) => void save(e)}>
          <label className="label" htmlFor="agent-model-input">{t("agModel")}</label>
          <input id="agent-model-input" dir="ltr" maxLength={100} value={value} onChange={(e) => setValue(e.target.value)} className={`${inputClass} font-mono`} placeholder="auto" />
          <p className="text-xs text-muted">{t("agModelHint")}</p>
          {error && <p role="alert" className="text-sm text-danger">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button onClick={() => setOpen(false)}>{t("cancel")}</Button>
            <Button type="submit" variant="primary" disabled={busy}>{t("save")}</Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
