"use client";

import Link from "next/link";
import { type FormEvent, useCallback, useState } from "react";
import { IconChevron } from "@/components/icons";
import { Guard } from "@/components/shell/app-shell";
import { Badge, Button, Card, ConfirmDialog, ErrorBox, Field, inputClass, PageHeader, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { addDoNotContact, type DncEntry, type DncKind, listDoNotContact, removeDoNotContact } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const KINDS: DncKind[] = ["email", "phone", "domain"];

function DoNotContactPage() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const canManage = session.can("leads.manage");
  const errorText = useApiErrorText();
  const errorMessage = useErrorMessage();
  const load = useCallback(() => listDoNotContact(), []);
  const { state, reload } = useApi(load);
  const [kind, setKind] = useState<DncKind>("email");
  const [value, setValue] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<DncEntry | null>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await addDoNotContact({ kind, value: value.trim(), reason: reason.trim() || null });
      setValue("");
      setReason("");
      void reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  async function remove() {
    if (!removing) return;
    setBusy(true);
    try {
      await removeDoNotContact(removing.id);
      setRemoving(null);
      void reload();
    } catch (err) {
      setError(errorText(err));
      setRemoving(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Link href="/leads" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-primary hover:underline">
        <IconChevron className="h-4 w-4 rotate-180 rtl:rotate-0" />
        {t("ldBack")}
      </Link>
      <PageHeader title={t("dncTitle")} subtitle={t("dncSubtitle")} />
      <div className="grid max-w-3xl gap-6">
        {canManage && (
          <Card>
            <form onSubmit={(e) => void add(e)} className="grid gap-3 sm:grid-cols-[9rem_1fr]" data-testid="dnc-form">
              <Field label={t("dncKind")}>
                <select value={kind} onChange={(e) => setKind(e.target.value as DncKind)} className={inputClass} data-testid="dnc-kind">
                  {KINDS.map((k) => <option key={k} value={k}>{td(`dncKind_${k}`, k)}</option>)}
                </select>
              </Field>
              <Field label={t("dncValue")}>
                <input dir="ltr" maxLength={255} required value={value} onChange={(e) => setValue(e.target.value)} className={inputClass} data-testid="dnc-value" />
              </Field>
              <div className="sm:col-span-2">
                <Field label={t("dncReason")}>
                  <input dir="auto" maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} className={inputClass} data-testid="dnc-reason" />
                </Field>
              </div>
              {error && <p role="alert" className="text-sm text-danger sm:col-span-2">{error}</p>}
              <div className="sm:col-span-2">
                <Button type="submit" variant="primary" disabled={busy || !value.trim()} data-testid="dnc-add">{t("dncAdd")}</Button>
              </div>
            </form>
          </Card>
        )}
        <Card>
          {state.kind === "loading" && <Skeleton className="h-24 w-full" />}
          {state.kind === "error" && <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />}
          {state.kind === "ready" && state.data.length === 0 && <p className="text-sm text-muted">{t("dncEmpty")}</p>}
          {state.kind === "ready" && state.data.length > 0 && (
            <ul className="grid gap-2 text-sm" data-testid="dnc-list">
              {state.data.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2 last:border-0">
                  <span className="min-w-0">
                    <Badge>{td(`dncKind_${d.kind}`, d.kind)}</Badge> <bdi dir="ltr" className="font-semibold">{d.value}</bdi>
                    <span className="block text-xs text-muted">
                      {d.reason && <bdi dir="auto">{d.reason} · </bdi>}
                      <bdi>{formatDateTime(lang, d.created_at)}</bdi>
                      {d.created_by && <> · {d.created_by.full_name}</>}
                    </span>
                  </span>
                  {canManage && <Button onClick={() => setRemoving(d)} className="text-danger" data-testid="dnc-remove">{t("puRemove")}</Button>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <ConfirmDialog
        open={removing !== null}
        title={t("puRemove")}
        message={removing?.value ?? ""}
        confirmLabel={t("puRemove")}
        danger
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setRemoving(null)}
      />
    </>
  );
}

export default function Page() {
  return (
    <Guard>
      <DoNotContactPage />
    </Guard>
  );
}
