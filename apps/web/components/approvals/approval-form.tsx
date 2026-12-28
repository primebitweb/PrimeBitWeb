"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import { cleanAmount } from "@/components/leads/lead-form";
import { Badge, Button, Field, inputClass, useApiErrorText } from "@/components/ui";
import {
  type ApprovalAction,
  type ApprovalCatalog,
  type ApprovalDetail,
  type ApprovalInput,
  type ApprovalStatus,
  ApiError,
  CURRENCIES,
  type Currency,
  type RiskLevel,
  getApprovalCatalog,
  requestApproval,
} from "@/lib/api";
import { usePrefs } from "@/lib/prefs";

export const approvalStatusTone = (s: ApprovalStatus) =>
  (s === "pending" ? "warn" : s === "approved" ? "primary" : s === "executed" ? "accent" : s === "rejected" ? "danger" : "neutral") as "warn" | "primary" | "accent" | "danger" | "neutral";

export function RiskBadge({ risk }: { risk: RiskLevel }) {
  const { td } = usePrefs();
  return <Badge tone={risk === "high" ? "danger" : risk === "medium" ? "warn" : "neutral"}>{td(`risk_${risk}`, risk)}</Badge>;
}

/** "3 h" / "2 d" left until an ISO time, in the UI language. */
export function TimeLeft({ iso }: { iso: string }) {
  const { t, lang } = usePrefs();
  const [now] = useState(() => Date.now()); // read the clock once, not on every render
  const ms = new Date(iso).getTime() - now;
  if (ms <= 0) return null;
  const hours = ms / 3_600_000;
  const fmt = new Intl.NumberFormat(lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB", { style: "unit", unit: hours >= 48 ? "day" : hours >= 1 ? "hour" : "minute", unitDisplay: "short", maximumFractionDigits: 0 });
  const value = hours >= 48 ? hours / 24 : hours >= 1 ? hours : ms / 60_000;
  return <span className={hours < 24 ? "text-danger" : "text-muted"}>{t("apTimeLeft", { time: fmt.format(Math.floor(value)) })}</span>;
}

/** Ask for approval of one exact action. */
export function ApprovalForm({ onSaved, onCancel }: { onSaved: (a: ApprovalDetail) => void; onCancel: () => void }) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  const [catalog, setCatalog] = useState<ApprovalCatalog | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [form, setForm] = useState({ action: "email.send" as ApprovalAction, title: "", target: "", content: "", amount: "", currency: "EGP" as Currency, hours: "72" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ text: string; field?: string } | null>(null);

  const loadCatalog = useCallback(() => {
    setCatalogError(null);
    getApprovalCatalog()
      // Workflow-only actions (team.announce) are asked for by workflows, never by people.
      .then((c) => setCatalog({ ...c, actions: c.actions.filter((a) => !a.workflow_only) }))
      .catch((err) => setCatalogError(errorText(err)));
    // errorText only formats; loading once per open is enough.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    // Initial load when the form opens; the retry button calls loadCatalog.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    loadCatalog();
  }, [loadCatalog]);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    setError(null);
  };
  const action = catalog?.actions.find((a) => a.key === form.action);
  const needsAmount = form.action === "payment.make";
  const ready = form.title.trim() && form.target.trim() && form.content.trim() && (!needsAmount || form.amount);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: ApprovalInput = { action: form.action, title: form.title.trim(), target: form.target.trim(), content: form.content.trim(), expires_in_hours: Number(form.hours) };
    if (action?.money && form.amount) {
      body.amount = form.amount.replace(/\.$/, "");
      body.currency = form.currency;
    }
    try {
      onSaved(await requestApproval(body));
    } catch (err) {
      const field = err instanceof ApiError && typeof err.detail?.field === "string" ? err.detail.field : undefined;
      setError({ text: err instanceof ApiError && err.status === 422 && !err.code ? t("err_validation") : errorText(err), field });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="grid gap-4" data-testid="approval-form" noValidate>
      <div className="grid gap-4 sm:grid-cols-[1fr_auto]">
        <Field label={t("apAction")}>
          <select name="action" value={form.action} onChange={set("action")} className={inputClass} disabled={!catalog}>
            {(catalog?.actions ?? []).map((a) => (
              <option key={a.key} value={a.key}>
                {td(`perm_${a.key}`, a.key)}
              </option>
            ))}
          </select>
          {catalogError && (
            <p role="alert" data-testid="approval-catalog-error" className="text-xs font-normal text-danger">
              {t("apCatalogFailed")} {catalogError}{" "}
              <button type="button" onClick={loadCatalog} className="font-semibold underline">
                {t("retry")}
              </button>
            </p>
          )}
        </Field>
        <div className="grid content-end pb-2">{action && <RiskBadge risk={action.risk} />}</div>
      </div>
      <Field label={t("apTitleField")}>
        <input name="title" dir="auto" maxLength={200} placeholder={t("apTitlePlaceholder")} value={form.title} onChange={set("title")} className={inputClass} />
      </Field>
      <Field label={t("apTarget")} hint={t("apTargetHint")}>
        <input name="target" dir="auto" maxLength={500} value={form.target} onChange={set("target")} className={inputClass} />
      </Field>
      <Field label={t("apContent")} hint={t("apContentHint")}>
        <textarea name="content" dir="auto" rows={6} maxLength={10000} value={form.content} onChange={set("content")} className={`${inputClass} h-auto py-2`} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        {action?.money && (
          <Field label={t("apAmount")}>
            <div className="flex" dir="ltr">
              <input
                name="amount"
                inputMode="decimal"
                autoComplete="off"
                placeholder="0"
                value={form.amount}
                onChange={(e) => {
                  setForm((f) => ({ ...f, amount: cleanAmount(e.target.value) }));
                  setError(null);
                }}
                className={`${inputClass} min-w-0 flex-1 tabular-nums${error?.field === "amount" ? " !border-danger" : ""}`}
              />
              <select name="currency" aria-label={t("ldCurrency")} value={form.currency} onChange={set("currency")} className={`${inputClass} !w-[5.5rem] shrink-0 border-s-0 px-2`}>
                {CURRENCIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          </Field>
        )}
        <Field label={t("apExpires")}>
          <select name="expires" value={form.hours} onChange={set("hours")} className={inputClass}>
            <option value="24">{t("apHours24")}</option>
            <option value="72">{t("apHours72")}</option>
            <option value="168">{t("apHours168")}</option>
            <option value="720">{t("apHours720")}</option>
          </select>
        </Field>
      </div>
      {error && (
        <p role="alert" className="bg-danger-soft p-3 text-sm text-danger" data-testid="form-error">
          {error.text}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>{t("cancel")}</Button>
        <Button type="submit" variant="primary" disabled={busy || !ready} data-testid="approval-save">
          {busy ? t("saving") : t("apNew")}
        </Button>
      </div>
    </form>
  );
}
