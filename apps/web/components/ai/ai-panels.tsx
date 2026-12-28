"use client";

import Link from "next/link";
import { type FormEvent, type ReactNode, useCallback, useState } from "react";
import { Badge, Button, Card, ConfirmDialog, Dialog, ErrorBox, Field, inputClass, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  AI_RUN_STATUSES,
  type AIModelList,
  type AIRunDetail,
  type AIRunPage,
  type AIStatus,
  type AITestResult,
  ApiError,
  getAIRun,
  listAIModels,
  listAIRuns,
  notificationsChanged,
  setAIPause,
  testAI,
} from "@/lib/api";
import { formatDateTime, formatNumber, formatShortDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const selectClass = "h-10 border border-border bg-surface px-3 text-sm outline-none focus:border-primary";

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 sm:grid-cols-[10rem_1fr] sm:gap-3">
      <dt className="label">{label}</dt>
      <dd className="min-w-0 break-words text-sm">{children}</dd>
    </div>
  );
}

export function statusTone(s: string): "accent" | "danger" | "warn" | "neutral" {
  return s === "success" ? "accent" : s === "error" ? "danger" : s === "blocked" ? "warn" : "neutral";
}

/** What a failed AI call shows: the explanation in the reader's language, the technical line on demand. */
function AIErrorBox({ error }: { error: ApiError }) {
  const { t } = usePrefs();
  const errorText = useApiErrorText();
  const runId = typeof error.detail?.run_id === "string" ? error.detail.run_id : null;
  return (
    <div role="alert" className="border border-danger bg-danger-soft p-4 text-sm" data-testid="ai-test-error">
      <p className="font-semibold text-danger">{t("aiTestFailed")}</p>
      <p className="mt-1">{errorText(error)}</p>
      <details className="mt-2 text-xs text-muted">
        <summary className="cursor-pointer">{t("aiTechnical")}</summary>
        <p className="mt-1 font-mono" dir="ltr">
          {error.code ?? "error"} — {error.message}
        </p>
        {runId && (
          <p className="mt-1">
            {t("aiRunNo")}: <bdi className="font-mono">{runId.slice(0, 8)}</bdi>
          </p>
        )}
      </details>
    </div>
  );
}

function SetupSteps() {
  const { t } = usePrefs();
  return (
    <div className="mt-4 border-s-2 border-mint bg-surface-2 p-4 text-sm" data-testid="ai-setup">
      <p className="font-semibold">{t("aiSetupTitle")}</p>
      <ol className="mt-2 grid list-decimal gap-1.5 ps-5">
        <li>{t("aiSetup1")}</li>
        <li>{t("aiSetup2")}</li>
        <li>{t("aiSetup3")}</li>
        <li>
          {t("aiSetup4")}
          <pre className="mt-1.5 overflow-x-auto border border-border bg-surface p-2 text-xs" dir="ltr">
            {"AI_PROVIDER=freellmapi\nAI_API_KEY=freellmapi-...\nAI_MODEL=auto"}
          </pre>
        </li>
        <li>{t("aiSetup5")}</li>
      </ol>
    </div>
  );
}

/** Provider, address, model, key (set or not — never the key itself), test button and its result. */
export function ConnectionCard({ status, onChanged }: { status: AIStatus; onChanged: () => void }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<AITestResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const canTest = session.can("settings.manage");
  const n = (v: number) => formatNumber(lang, v);

  async function run(model?: string) {
    setBusy(true);
    setResult(null);
    setError(null);
    try {
      setResult(await testAI(model));
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(String(err)));
    } finally {
      setBusy(false);
      onChanged();
    }
  }

  return (
    <Card
      title={t("aiConnection")}
      action={<Badge tone={status.verified ? "accent" : "neutral"}>{status.verified ? t("aiVerified") : t("aiNotVerified")}</Badge>}
    >
      <dl className="grid gap-3" data-testid="ai-connection">
        <Row label={t("aiProvider")}>
          <span data-testid="ai-provider">{td(`aiProvider_${status.provider}`, status.provider)}</span>
        </Row>
        <Row label={t("aiAddress")}>{status.base_url ? <bdi dir="ltr" className="font-mono text-xs">{status.base_url}</bdi> : "—"}</Row>
        <Row label={t("aiModel")}>{status.model ? <bdi dir="ltr" className="font-mono text-xs">{status.model}</bdi> : "—"}</Row>
        <Row label={t("aiKey")}>
          <span data-testid="ai-key" className={!status.key_configured ? "text-muted" : ["unified", "custom"].includes(status.key_kind) ? "text-accent" : "text-danger"}>
            {!status.key_configured ? t("aiKeyMissing") : ["unified", "custom"].includes(status.key_kind) ? `✓ ${t("aiKeySet")}` : `⚠ ${t("aiKeySet")}`}
          </span>
          {["licence", "spaces", "short", "other"].includes(status.key_kind) && (
            <span role="alert" className="mt-1 block text-xs text-danger" data-testid="ai-key-warning">
              {td(`aiKeyKind_${status.key_kind}`, "")}
            </span>
          )}
        </Row>
        <Row label={t("aiTimeout")}>{t("aiSeconds", { n: n(status.timeout_seconds) })}</Row>
      </dl>
      {!status.configured && <SetupSteps />}
      {status.configured && canTest && (
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Button variant="primary" onClick={() => void run()} disabled={busy} data-testid="ai-test">
            {busy ? t("aiTesting") : t("aiTest")}
          </Button>
        </div>
      )}
      {result && (
        <div className="mt-4 border border-accent bg-accent-soft p-4 text-sm" data-testid="ai-test-ok">
          <p className="font-semibold text-accent">✓ {t("aiTestOk")}</p>
          <dl className="mt-2 grid gap-2">
            <Row label={t("aiReply")}>
              <bdi dir="auto" data-testid="ai-test-reply">
                {result.reply}
              </bdi>
            </Row>
            <Row label={t("aiModelUsed")}>
              <bdi dir="ltr" className="font-mono text-xs">{result.model_used ?? "—"}</bdi>
            </Row>
            <Row label={t("aiTime")}>
              <bdi className="tabular-nums">{t("aiMs", { n: n(result.latency_ms) })}</bdi>
            </Row>
            <Row label={t("aiTokens")}>{result.total_tokens !== null ? <bdi className="tabular-nums">{n(result.total_tokens)}</bdi> : t("aiNotReported")}</Row>
          </dl>
        </div>
      )}
      {error && (
        <div className="mt-4">
          <AIErrorBox error={error} />
        </div>
      )}
      {status.configured && canTest && <ModelsList current={status.model} onTry={(m) => void run(m)} busy={busy} />}
    </Card>
  );
}

function ModelsList({ current, onTry, busy }: { current: string | null; onTry: (m: string) => void; busy: boolean }) {
  const { t } = usePrefs();
  const errorText = useApiErrorText();
  const [models, setModels] = useState<AIModelList | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function load() {
    setLoading(true);
    setError(null);
    try {
      setModels(await listAIModels());
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  }
  return (
    <div className="mt-5 border-t border-border pt-4">
      {!models && (
        <Button onClick={() => void load()} disabled={loading} data-testid="ai-models-load">
          {loading ? t("loading") : t("aiModelsLoad")}
        </Button>
      )}
      {error && (
        <p role="alert" className="mt-2 text-sm text-danger" data-testid="ai-models-error">
          {error}
        </p>
      )}
      {models && (
        <div data-testid="ai-models">
          <p className="text-sm font-semibold">{t("aiModels")}</p>
          <p className="mt-1 text-xs text-muted">{t("aiModelsHint")}</p>
          {models.models.length === 0 ? (
            <p className="mt-2 text-sm text-muted">{t("aiModelsEmpty")}</p>
          ) : (
            <ul className="mt-2 max-h-64 divide-y divide-border overflow-y-auto border border-border">
              {models.models.map((m) => (
                <li key={m.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                  <span className="min-w-0 break-all font-mono text-xs" dir="ltr">
                    {m.id}
                    {m.id === current && <span className="ms-2 font-sans text-accent">({t("aiCurrent")})</span>}
                  </span>
                  <button type="button" disabled={busy} onClick={() => onTry(m.id)} className="shrink-0 text-xs font-semibold text-primary hover:underline disabled:opacity-50">
                    {t("aiTryModel")}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function Meter({ label, used, limit }: { label: string; used: number; limit: number }) {
  const { t, lang } = usePrefs();
  const n = (v: number) => formatNumber(lang, v);
  const pct = limit ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 text-sm">
        <span className="label">{label}</span>
        <bdi className="tabular-nums">{limit ? t("aiOfLimit", { used: n(used), limit: n(limit) }) : `${n(used)} · ${t("aiNoLimit")}`}</bdi>
      </div>
      <div className="mt-1.5 h-2 bg-surface-2" aria-hidden="true">
        <div className={`h-2 ${pct >= 90 ? "bg-danger" : pct >= 70 ? "bg-warn" : "bg-primary"}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function UsageCard({ status }: { status: AIStatus }) {
  const { t } = usePrefs();
  const u = status.usage_today;
  return (
    <Card title={t("aiUsageToday")}>
      <div className="grid gap-4" data-testid="ai-usage">
        <Meter label={t("aiRequests")} used={u.requests} limit={u.request_limit} />
        <Meter label={t("aiTokens")} used={u.tokens} limit={u.token_limit} />
      </div>
    </Card>
  );
}

/** Global AI pause (agents.control): reason required to pause, confirm to resume. */
export function PauseCard({ status, onChanged }: { status: AIStatus; onChanged: (s: AIStatus) => void }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const [dialog, setDialog] = useState<"on" | "off" | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const can = session.can("agents.control");
  const p = status.paused;

  async function change(active: boolean) {
    setBusy(true);
    setError(null);
    try {
      onChanged(await setAIPause(active, active ? reason.trim() : undefined));
      setDialog(null);
      setReason("");
      notificationsChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className={p.active ? "border-warn" : ""}>
      <div className="flex flex-wrap items-center justify-between gap-4" data-testid="ai-pause">
        <div className="min-w-0">
          <p className="flex items-center gap-2 font-semibold">
            {t("aiPauseTitle")}
            {p.active && <Badge tone="warn">{t("aiStatus_blocked")}</Badge>}
          </p>
          <p className="mt-1 text-xs text-muted">{t("aiPauseHint")}</p>
          <p className="mt-1 text-xs text-muted" data-testid="ai-pause-where">
            {t("aiPauseWhere")}{" "}
            {session.can("audit.read") && (
              <Link href="/activity" className="font-semibold text-primary hover:underline">
                {t("aiPauseWhereLink")}
              </Link>
            )}
          </p>
          {p.active && (
            <p className="mt-1 text-xs text-warn" data-testid="ai-paused-info">
              {t("aiPausedBanner")} {p.reason && <bdi dir="auto">— {p.reason}</bdi>}
              {p.changed_by && p.changed_at && <span className="block">{t("aiPausedBy", { name: p.changed_by.full_name, when: formatDateTime(lang, p.changed_at) })}</span>}
            </p>
          )}
          {status.emergency_stop && <p className="mt-1 text-xs text-danger">{t("aiEmergencyNote")}</p>}
        </div>
        {can &&
          (p.active ? (
            <Button onClick={() => setDialog("off")} data-testid="ai-resume">
              {t("aiResume")}
            </Button>
          ) : (
            <Button onClick={() => setDialog("on")} data-testid="ai-pause-on">
              {t("aiPause")}
            </Button>
          ))}
      </div>
      <Dialog title={t("aiPauseTitle")} open={dialog === "on"} onClose={() => setDialog(null)} testId="ai-pause-dialog">
        <form
          className="grid gap-4"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void change(true);
          }}
        >
          <p className="text-sm">{t("aiPauseHint")}</p>
          <Field label={t("aiPauseReason")}>
            <textarea name="ai_pause_reason" dir="auto" rows={3} maxLength={500} required value={reason} onChange={(e) => setReason(e.target.value)} className={`${inputClass} h-auto py-2`} />
          </Field>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button onClick={() => setDialog(null)}>{t("cancel")}</Button>
            <Button type="submit" variant="primary" disabled={busy || !reason.trim()} data-testid="ai-pause-confirm">
              {t("aiPause")}
            </Button>
          </div>
        </form>
      </Dialog>
      <ConfirmDialog open={dialog === "off"} title={t("aiResume")} message={t("aiResumeConfirm")} confirmLabel={t("aiResume")} busy={busy} onConfirm={() => void change(false)} onClose={() => setDialog(null)} />
    </Card>
  );
}

const PAGE_SIZE = 20;

/** Execution log: newest first, filter by result, open a run for its previews. */
export function RunsLog({ refreshKey }: { refreshKey: number }) {
  const { t, td, lang } = usePrefs();
  const errorMessage = useErrorMessage();
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const load = useCallback(() => {
    void refreshKey; // a new test or pause on this page reloads the log
    return listAIRuns({ status: status || undefined, offset, limit: PAGE_SIZE });
  }, [status, offset, refreshKey]);
  const { state, reload } = useApi(load);
  const [last, setLast] = useState<AIRunPage | null>(null);
  if (state.kind === "ready" && state.data !== last) setLast(state.data);
  const data = state.kind === "ready" ? state.data : state.kind === "loading" ? last : null;
  const n = (v: number) => formatNumber(lang, v);

  return (
    <Card
      title={t("aiLog")}
      className="p-0"
      action={
        <select value={status} onChange={(e) => {
            setStatus(e.target.value);
            setOffset(0);
          }} aria-label={t("aiAllStatuses")} className={selectClass} data-testid="ai-runs-filter">
          <option value="">{t("aiAllStatuses")}</option>
          {AI_RUN_STATUSES.map((s) => (
            <option key={s} value={s}>
              {td(`aiStatus_${s}`, s)}
            </option>
          ))}
        </select>
      }
    >
      {state.kind === "loading" && !data && <Skeleton className="h-40 w-full" />}
      {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
      {data && data.total === 0 && (
        <p className="p-6 text-center text-sm text-muted" data-testid="ai-runs-empty">
          {t("aiLogEmpty")}
        </p>
      )}
      {data && data.total > 0 && (
        <>
          <ul className={`divide-y divide-border border-t border-border transition-opacity ${state.kind === "loading" ? "opacity-60" : ""}`} data-testid="ai-runs">
            {data.items.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => setOpen(r.id)} className="flex w-full flex-wrap items-center justify-between gap-3 px-4 py-3 text-start hover:bg-surface-2" data-testid="ai-run" data-status={r.status}>
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold">{td(`aiPurpose_${r.purpose}`, r.purpose)}</span>
                    <span className="mt-0.5 flex flex-wrap gap-x-2 text-xs text-muted">
                      <bdi className="tabular-nums">{formatShortDateTime(lang, r.started_at)}</bdi>
                      <bdi dir="ltr" className="font-mono">{r.model_used ?? r.model ?? "—"}</bdi>
                      {r.requested_by && <span>· {r.requested_by.full_name}</span>}
                      {r.agent && <span>· {r.agent.name}</span>}
                    </span>
                    {r.error_code && <span className="mt-0.5 block text-xs text-danger">{td(`err_${r.error_code}`, r.error_code)}</span>}
                  </span>
                  <span className="flex items-center gap-3 text-xs text-muted tabular-nums">
                    {r.latency_ms !== null && <bdi>{t("aiMs", { n: n(r.latency_ms) })}</bdi>}
                    {r.total_tokens !== null && <bdi>{t("aiTokensN", { n: n(r.total_tokens) })}</bdi>}
                    <Badge tone={statusTone(r.status)}>{td(`aiStatus_${r.status}`, r.status)}</Badge>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 text-sm">
            <span className="text-muted tabular-nums">{t("clShowing", { from: n(data.offset + 1), to: n(data.offset + data.items.length), total: n(data.total) })}</span>
            <div className="flex gap-2">
              <Button disabled={data.offset === 0} onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}>
                {t("clPrev")}
              </Button>
              <Button disabled={data.offset + data.items.length >= data.total} onClick={() => setOffset((o) => o + PAGE_SIZE)}>
                {t("clNext")}
              </Button>
            </div>
          </div>
        </>
      )}
      <RunDialog id={open} onClose={() => setOpen(null)} />
    </Card>
  );
}

function RunDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { t } = usePrefs();
  return (
    <Dialog title={t("aiRunTitle")} open={Boolean(id)} onClose={onClose} testId="ai-run-dialog" wide>
      {id && <RunContent key={id} id={id} />}
    </Dialog>
  );
}

function RunContent({ id }: { id: string }) {
  const errorMessage = useErrorMessage();
  const load = useCallback(() => getAIRun(id), [id]);
  const { state } = useApi(load);
  if (state.kind === "loading") return <Skeleton className="h-40 w-full" />;
  if (state.kind === "error") return <p className="text-sm text-danger">{errorMessage(state)}</p>;
  return <RunBody r={state.data} />;
}

function RunBody({ r }: { r: AIRunDetail }) {
  const { t, td, lang } = usePrefs();
  const n = (v: number) => formatNumber(lang, v);
  return (
    <div className="grid gap-4">
      <dl className="grid gap-2.5">
        <Row label={t("clStatus")}>
          <Badge tone={statusTone(r.status)}>{td(`aiStatus_${r.status}`, r.status)}</Badge>
        </Row>
        {r.error_code && (
          <Row label={t("aiTestFailed")}>
            <span className="text-danger">{td(`err_${r.error_code}`, r.error_code)}</span>
            {r.error_message && (
              <span className="mt-1 block font-mono text-xs text-muted" dir="ltr">
                {r.error_message}
              </span>
            )}
          </Row>
        )}
        <Row label={t("aiModel")}>
          <bdi dir="ltr" className="font-mono text-xs">
            {r.model ?? "—"}
            {r.model_used && r.model_used !== r.model ? ` → ${r.model_used}` : ""}
          </bdi>
        </Row>
        <Row label={t("aiTime")}>
          <bdi className="tabular-nums">
            {formatDateTime(lang, r.started_at)}
            {r.latency_ms !== null && ` · ${t("aiMs", { n: n(r.latency_ms) })}`}
          </bdi>
        </Row>
        <Row label={t("aiTokens")}>
          {r.usage_reported ? (
            <bdi className="tabular-nums">
              {n(r.prompt_tokens ?? 0)} + {n(r.completion_tokens ?? 0)} = {n(r.total_tokens ?? 0)}
            </bdi>
          ) : (
            t("aiNotReported")
          )}
        </Row>
        <Row label={t("aiAttempts")}>
          <bdi className="tabular-nums">{n(r.attempts)}</bdi>
          {r.structured && <span className="ms-2 text-xs text-muted">· {t("aiStructured")}</span>}
        </Row>
        {(r.requested_by || r.agent) && <Row label={t("aiBy")}>{r.agent ? r.agent.name : r.requested_by?.full_name}</Row>}
      </dl>
      {r.input_preview && (
        <div>
          <p className="label">{t("aiAsked")}</p>
          <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap border border-border bg-surface-2 p-3 text-xs" dir="auto" data-testid="ai-run-input">
            {r.input_preview}
          </pre>
        </div>
      )}
      {r.output_preview && (
        <div>
          <p className="label">{t("aiAnswered")}</p>
          <pre className="mt-1 max-h-56 overflow-auto whitespace-pre-wrap border border-border bg-surface-2 p-3 text-xs" dir="auto" data-testid="ai-run-output">
            {r.output_preview}
          </pre>
        </div>
      )}
      <p className="text-xs text-muted">{t("aiPreviewNote")}</p>
    </div>
  );
}
