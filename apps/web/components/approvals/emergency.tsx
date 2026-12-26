"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, ConfirmDialog, Dialog, Field, inputClass, useApiErrorText } from "@/components/ui";
import { type EmergencyState, getEmergencyStop, setEmergencyStop } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const EVENT = "pbw:emergency-changed";

/** Current emergency-stop state; refreshed on focus and whenever it is changed in this tab. */
export function useEmergency() {
  const session = useSession();
  const [state, setState] = useState<EmergencyState | null>(null);
  const signedIn = session.status === "authenticated";
  const load = useCallback(() => {
    if (!signedIn) return;
    getEmergencyStop()
      .then(setState)
      .catch(() => undefined);
  }, [signedIn]);
  useEffect(() => {
    load();
    window.addEventListener(EVENT, load);
    window.addEventListener("focus", load);
    return () => {
      window.removeEventListener(EVENT, load);
      window.removeEventListener("focus", load);
    };
  }, [load]);
  return { state, reload: load };
}

/** Red bar under the header for everyone while the emergency stop is on. */
export function EmergencyBanner() {
  const { t } = usePrefs();
  const { state } = useEmergency();
  if (!state?.active) return null;
  return (
    <div role="alert" className="border-b border-danger bg-danger px-4 py-2.5 text-sm text-white lg:px-6" data-testid="emergency-banner">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2">
        <span>
          <strong className="font-semibold">{t("esBanner")}</strong>
          {state.reason && (
            <span className="ms-2 opacity-90" dir="auto">
              {t("esBannerReason", { reason: state.reason })}
            </span>
          )}
        </span>
        <Link href="/approvals" className="font-semibold underline underline-offset-2">
          {t("navApprovals")}
        </Link>
      </div>
    </div>
  );
}

/** On/off control (agents.control) shown on the Approvals page; read-only state for everyone else. */
export function EmergencyControl() {
  const { t, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const { state, reload } = useEmergency();
  const [dialog, setDialog] = useState<"on" | "off" | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const canControl = session.can("agents.control");

  async function change(active: boolean) {
    setBusy(true);
    setError(null);
    try {
      await setEmergencyStop(active, active ? reason.trim() : undefined);
      setDialog(null);
      setReason("");
      reload();
      window.dispatchEvent(new Event(EVENT));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (!state) return null;
  return (
    <Card className={state.active ? "border-danger" : ""}>
      <div className="flex flex-wrap items-center justify-between gap-4" data-testid="emergency-control">
        <div className="min-w-0">
          <p className="flex items-center gap-2 font-semibold">
            {t("esTitle")}
            <Badge tone={state.active ? "danger" : "neutral"}>{state.active ? t("esOn") : t("esOff")}</Badge>
          </p>
          <p className="mt-1 text-xs text-muted">{t("esHint")}</p>
          {state.active && state.changed_at && (
            <p className="mt-1 text-xs text-danger">
              {t("esOnSince", { date: formatDateTime(lang, state.changed_at) })}
              {state.reason && <span dir="auto"> — {state.reason}</span>}
            </p>
          )}
        </div>
        {canControl &&
          (state.active ? (
            <Button onClick={() => setDialog("off")} data-testid="emergency-off">
              {t("esDeactivate")}
            </Button>
          ) : (
            <Button variant="primary" className="!border-danger !bg-danger" onClick={() => setDialog("on")} data-testid="emergency-on">
              {t("esActivate")}
            </Button>
          ))}
      </div>
      <Dialog title={t("esTitle")} open={dialog === "on"} onClose={() => setDialog(null)} testId="emergency-dialog">
        <form
          className="grid gap-4"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void change(true);
          }}
        >
          <p className="text-sm">{t("esHint")}</p>
          <Field label={t("esReason")}>
            <textarea name="emergency_reason" dir="auto" rows={3} maxLength={500} required value={reason} onChange={(e) => setReason(e.target.value)} className={`${inputClass} h-auto py-2`} />
          </Field>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button onClick={() => setDialog(null)}>{t("cancel")}</Button>
            <Button type="submit" variant="primary" className="!border-danger !bg-danger" disabled={busy || !reason.trim()} data-testid="emergency-confirm">
              {t("esActivate")}
            </Button>
          </div>
        </form>
      </Dialog>
      <ConfirmDialog
        open={dialog === "off"}
        title={t("esDeactivate")}
        message={t("esConfirmOff")}
        confirmLabel={t("esDeactivate")}
        busy={busy}
        onConfirm={() => void change(false)}
        onClose={() => setDialog(null)}
      />
    </Card>
  );
}
