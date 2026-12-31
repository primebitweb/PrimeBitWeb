"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useState } from "react";
import { IconPlay } from "@/components/icons";
import { Badge, Button, Card, ErrorBox, Field, PageHeader, Skeleton, inputClass, useApiErrorText, useErrorMessage } from "@/components/ui";
import { EngineCard } from "@/components/workflows/engine-card";
import { aiSteps, pick, RunStatusBadge, useScheduleText, weekdayNames } from "@/components/workflows/shared";
import { useApi } from "@/hooks/use-api";
import { getWorkflow, runWorkflow, updateWorkflow, type WorkflowDetail as Detail, type WorkflowStepDef, type WorkflowTrigger } from "@/lib/api";
import { formatRelative, formatShortDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

function ScheduleForm({ w, onSaved }: { w: Detail; onSaved: (w: Detail) => void }) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [form, setForm] = useState({ trigger: w.trigger, time: w.trigger_time ?? "08:30", day: String(w.trigger_weekday ?? 6), monthday: String(w.trigger_monthday ?? 1) });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const days = weekdayNames(lang);

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const saved = await updateWorkflow(w.key, {
        trigger: form.trigger,
        trigger_time: form.trigger === "manual" ? null : form.time,
        trigger_weekday: form.trigger === "weekly" ? Number(form.day) : null,
        ...(form.trigger === "monthly" ? { trigger_monthday: Number(form.monthday) } : {}),
      });
      onSaved(saved);
      setMsg({ ok: true, text: t("wfSaved") });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="grid gap-3" data-testid="schedule-form">
      <div className="grid gap-3">
        <Field label={t("wfTrigger")}>
          <select value={form.trigger} onChange={(e) => setForm((f) => ({ ...f, trigger: e.target.value as WorkflowTrigger }))} className={inputClass} name="trigger">
            {(["manual", "daily", "weekly", "monthly"] as const).map((x) => (
              <option key={x} value={x}>
                {td(`wfTrigger_${x}`, x)}
              </option>
            ))}
          </select>
        </Field>
        {form.trigger !== "manual" && (
          <Field label={t("wfTime")}>
            <input type="time" value={form.time} onChange={(e) => setForm((f) => ({ ...f, time: e.target.value }))} className={`${inputClass} text-start`} name="time" dir="ltr" required />
          </Field>
        )}
        {form.trigger === "monthly" && (
          <Field label={t("wfMonthDay")} hint={t("wfMonthDayHint")}>
            <select value={form.monthday} onChange={(e) => setForm((f) => ({ ...f, monthday: e.target.value }))} className={inputClass} name="monthday">
              {Array.from({ length: 28 }, (_, i) => (
                <option key={i + 1} value={i + 1}>
                  {i + 1}
                </option>
              ))}
            </select>
          </Field>
        )}
        {form.trigger === "weekly" && (
          <Field label={t("wfDay")}>
            <select value={form.day} onChange={(e) => setForm((f) => ({ ...f, day: e.target.value }))} className={inputClass} name="day">
              {days.map((d, i) => (
                <option key={i} value={i}>
                  {d}
                </option>
              ))}
            </select>
          </Field>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variant="primary" disabled={busy} data-testid="schedule-save">
          {t("wfSave")}
        </Button>
        {msg && (
          <span role={msg.ok ? "status" : "alert"} className={`text-sm ${msg.ok ? "text-accent" : "text-danger"}`} data-testid="schedule-message">
            {msg.text}
          </span>
        )}
      </div>
    </form>
  );
}

function StepLine({ s, index }: { s: WorkflowStepDef; index: number }) {
  const { t, td, lang } = usePrefs();
  const bits: string[] = [];
  if (s.type === "agent_task") {
    bits.push(td(`kind_${String(s.kind)}`, String(s.kind)));
    bits.push(s.use_tools === false ? t("wfStepNoData") : t("wfStepUsesData"));
    if (Number(s.retries ?? 2) > 0) bits.push(t("wfRetries", { n: Number(s.retries ?? 2) }));
  } else if (s.type === "notify") {
    const to = String(s.to ?? "owner");
    bits.push(to === "owner" ? t("wfStepTo_owner") : t("wfStepTo_any", { perm: td(`perm_${to.replace("permission:", "")}`, to) }));
  } else if (s.type === "approval") {
    bits.push(t("wfStepApproval", { action: td(`perm_${String(s.action)}`, String(s.action)) }));
  } else if (s.type === "announce") {
    bits.push(t("wfStepAnnounce"));
  } else if (s.type === "finance_check") {
    bits.push(t("wfStepFinanceCheck", { n: Number(s.due_days ?? 3) }));
  } else if (s.type === "monthly_invoices") {
    bits.push(t("wfStepMonthlyInvoices"));
  } else if (s.type === "team_leads") {
    bits.push(t("wfStepTeamLeads"));
  } else if (s.type === "leads_report") {
    bits.push(t("wfStepLeadsReport", { n: Number(s.days ?? 7) }));
  }
  if (s.when) bits.push(t("wfStepWhen"));
  return (
    <li className="flex gap-3 py-3" data-testid="workflow-step">
      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-surface-2 text-xs font-bold tabular-nums">{index + 1}</span>
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2 font-semibold">
          {pick(lang, s.title.en, s.title.ar)} <Badge>{td(`wfType_${s.type}`, s.type)}</Badge>
        </p>
        <p className="mt-0.5 text-xs text-muted">{bits.join(" · ")}</p>
      </div>
    </li>
  );
}

export function WorkflowDetail({ workflowKey }: { workflowKey: string }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const schedule = useScheduleText();
  const load = useCallback(() => getWorkflow(workflowKey), [workflowKey]);
  const { state, reload, setData } = useApi(load);
  const [busy, setBusy] = useState<"toggle" | "run" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [now] = useState(() => Date.now());
  const canManage = session.can("workflows.manage");

  if (state.kind === "loading") return <Skeleton className="h-96 w-full" />;
  if (state.kind === "error") return <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />;
  const w = state.data;
  const ai = aiSteps(w.steps);

  async function toggle() {
    setBusy("toggle");
    setError(null);
    try {
      setData(await updateWorkflow(w.key, { enabled: !w.enabled }));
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
    <>
      <p className="mb-2 text-sm">
        <Link href="/workflows" className="text-primary hover:underline">
          {t("wfAll")}
        </Link>
      </p>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-2">
            {pick(lang, w.name, w.name_ar)}
            <Badge tone={w.enabled ? "accent" : "neutral"}>{w.enabled ? t("wfOn") : t("wfOff")}</Badge>
          </span>
        }
        subtitle={pick(lang, w.description, w.description_ar)}
        action={
          canManage ? (
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => void run()} disabled={busy !== null || w.active_run !== null} data-testid="workflow-run">
                <IconPlay className="h-3.5 w-3.5" /> {busy === "run" ? t("wfRunning") : t("wfRunNow")}
              </Button>
              <Button variant={w.enabled ? "secondary" : "primary"} onClick={() => void toggle()} disabled={busy !== null} data-testid="workflow-toggle">
                {w.enabled ? t("wfTurnOff") : t("wfTurnOn")}
              </Button>
            </div>
          ) : (
            <Badge>{t("readOnly")}</Badge>
          )
        }
      />
      <EngineCard />
      {error && (
        <p role="alert" className="mb-4 text-sm text-danger" data-testid="workflow-error">
          {error}
        </p>
      )}

      <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
        <div className="grid content-start gap-4">
          <Card title={t("wfStepsTitle")}>
            <ol className="divide-y divide-border" data-testid="workflow-steps">
              {w.steps.map((s, i) => (
                <StepLine key={s.key} s={s} index={i} />
              ))}
            </ol>
          </Card>
          <Card title={t("wfRecentRuns")} className="p-0">
            {w.runs.length === 0 ? (
              <p className="p-4 text-sm text-muted">{t("wfNoRuns")}</p>
            ) : (
              <ul className="divide-y divide-border" data-testid="workflow-runs">
                {w.runs.map((r) => (
                  <li key={r.id}>
                    <Link href={`/workflows/runs/${r.id}`} className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 hover:bg-surface-2" data-testid="run-row">
                      <bdi className="font-mono text-sm">{r.code}</bdi>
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
        </div>

        <div className="grid content-start gap-4">
          <Card title={t("wfSchedule")}>
            <p className="text-sm font-semibold" data-testid="workflow-schedule">
              {schedule(w)}
            </p>
            <p className="mt-1 text-xs text-muted">
              {t("wfSteps", { n: w.steps.length })}
              {ai > 0 && <> · {t("wfAiSteps", { n: ai })}</>}
            </p>
            <dl className="mt-3 grid gap-3 text-sm">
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
              {w.enabled && w.owner && (
                <div>
                  <dt className="label">{t("wfOwner")}</dt>
                  <dd className="mt-0.5">
                    <bdi className="font-semibold">{w.owner.full_name}</bdi>
                    <p className="text-xs text-muted">{t("wfOwnerHint")}</p>
                  </dd>
                </div>
              )}
            </dl>
            {!w.enabled && w.trigger !== "manual" && <p className="mt-3 text-xs text-muted">{t("wfOnHint")}</p>}
            {canManage && (
              <div className="mt-4 border-t border-border pt-4">
                <ScheduleForm w={w} onSaved={setData} />
              </div>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
