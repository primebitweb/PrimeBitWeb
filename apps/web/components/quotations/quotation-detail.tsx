"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { QuotationDocument } from "@/components/quotations/quotation-document";
import { QuotationForm } from "@/components/quotations/quotation-form";
import { EmailHistory, SendEmailButton, SentNotice } from "@/components/quotations/send-email";
import { cleanAmount } from "@/components/leads/lead-form";
import { Badge, Button, Card, ConfirmDialog, ErrorBox, inputClass, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { deleteQuotation, duplicateQuotation, getQuotation, invoiceFromQuotation, type SentInfo, type QuotationDetail, type QuotationItem, type QuotationStatus, setQuotationStatus } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const TONE = { draft: "neutral", sent: "primary", accepted: "accent", rejected: "danger", cancelled: "neutral" } as const;

export function StatusBadge({ q }: { q: Pick<QuotationItem, "status" | "is_expired"> }) {
  const { t, td } = usePrefs();
  return (
    <span className="inline-flex flex-wrap gap-1.5" data-testid="q-status" data-status={q.is_expired ? "expired" : q.status}>
      <Badge tone={TONE[q.status]}>{td(`qst_${q.status}`, q.status)}</Badge>
      {q.is_expired && <Badge tone="warn">{t("qExpired")}</Badge>}
    </span>
  );
}

/** Warnings of a quotation just made from an AI draft are handed over through sessionStorage. */
export const WARNINGS_KEY = (id: string) => `quotation-warnings:${id}`;

type Act = Exclude<QuotationStatus, "draft"> | "delete";

/** On an accepted quotation: invoice it in full or by payment stage (50 / 30 / 20 or any %), never past 100%. */
function InvoiceQuotation({ q }: { q: QuotationDetail }) {
  const { t } = usePrefs();
  const router = useRouter();
  const errorText = useApiErrorText();
  const [custom, setCustom] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const done = Number(q.invoiced_percent);
  const left = Math.round((100 - done) * 100) / 100;
  async function make(percent: string) {
    setBusy(true);
    setError(null);
    try {
      const inv = await invoiceFromQuotation(q.id, percent);
      router.push(`/invoices/${inv.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }
  return (
    <Card title={t("qInvoiceTitle")} className="print:hidden">
      <div className="grid gap-3" data-testid="q-invoice">
        <p className="text-sm text-muted">
          {done > 0 ? t("qInvoiced", { done: done, left: left }) : t("qNotInvoiced")}{" "}
        </p>
        {left > 0 && (
          <div className="flex flex-wrap items-end gap-2">
            {done === 0 && <Button variant="primary" disabled={busy} onClick={() => void make("100")} data-testid="q-invoice-full">{t("qInvoiceFull")}</Button>}
            {["50", "30", "20"].filter((p) => Number(p) <= left).map((p) => (
              <Button key={p} disabled={busy} onClick={() => void make(p)} data-testid={`q-invoice-${p}`}>{t("qInvoiceStage", { p })}</Button>
            ))}
            <label className="grid gap-1 text-xs text-muted">
              {t("qInvoiceOther")}
              <span className="flex gap-1">
                <input inputMode="decimal" value={custom} onChange={(e) => setCustom(cleanAmount(e.target.value))} className={`${inputClass} !w-20`} aria-label={t("qInvoiceOther")} data-testid="q-invoice-custom" />
                <Button disabled={busy || !custom} onClick={() => void make(custom)} data-testid="q-invoice-custom-go">%</Button>
              </span>
            </label>
          </div>
        )}
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      </div>
    </Card>
  );
}

export function QuotationView({ quotationId }: { quotationId: string }) {
  const { t, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const canManage = session.can("quotations.manage");
  const load = useCallback(() => getQuotation(quotationId), [quotationId]);
  const { state, reload } = useApi(load);
  const [editing, setEditing] = useState(false);
  const [sentInfo, setSentInfo] = useState<SentInfo | null>(null);
  const [confirm, setConfirm] = useState<Act | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [warnings] = useState<string[]>(() => {
    try {
      const raw = typeof window === "undefined" ? null : sessionStorage.getItem(WARNINGS_KEY(quotationId));
      return raw ? (JSON.parse(raw) as string[]) : [];
    } catch {
      return [];
    }
  });
  // shown once: forget them after this visit
  useEffect(() => {
    try {
      sessionStorage.removeItem(WARNINGS_KEY(quotationId));
    } catch {
      /* storage unavailable */
    }
  }, [quotationId]);

  if (state.kind === "loading") return <Skeleton className="h-96 w-full" />;
  if (state.kind === "error") return <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />;
  const q: QuotationDetail = state.data;

  async function run(act: Act) {
    setBusy(true);
    setError(null);
    try {
      if (act === "delete") {
        await deleteQuotation(q.id);
        router.push("/quotations");
        return;
      }
      await setQuotationStatus(q.id, act);
      setConfirm(null);
      void reload();
    } catch (err) {
      setError(errorText(err));
      setConfirm(null);
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    setBusy(true);
    setError(null);
    try {
      const c = await duplicateQuotation(q.id);
      router.push(`/quotations/${c.id}`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const customerHref = q.customer.kind && q.customer.id ? `/${q.customer.kind === "lead" ? "leads" : "clients"}/${q.customer.id}` : null;
  const confirmText: Record<Act, [string, string]> = {
    sent: [t("qMarkSent"), t("qMarkSentConfirm")],
    accepted: [t("qMarkAccepted"), t("qMarkAcceptedConfirm")],
    rejected: [t("qMarkRejected"), t("qMarkRejectedConfirm")],
    cancelled: [t("qCancelQ"), t("qCancelConfirm")],
    delete: [t("qDelete"), t("qDeleteConfirm", { code: q.code })],
  };

  return (
    <div className="grid min-w-0 gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3 print:hidden">
        <div className="min-w-0">
          <Link href="/quotations" className="text-sm text-muted hover:underline">
            {t("qBack")}
          </Link>
          <h1 className="mt-1 flex flex-wrap items-center gap-2 text-2xl font-bold">
            <bdi dir="auto">{q.title}</bdi> <bdi className="font-mono text-sm font-normal text-muted">{q.code}</bdi>
          </h1>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted">
            <StatusBadge q={q} />
            {customerHref ? <Link href={customerHref} className="hover:underline"><bdi>{q.customer.name}</bdi></Link> : <bdi>{q.customer.name}</bdi>}
            {q.sent_at && <span>· {t("qSentAt", { date: formatDateTime(lang, q.sent_at) })}</span>}
            {q.decided_at && <span>· {t("qDecidedAt", { date: formatDateTime(lang, q.decided_at) })}</span>}
            {q.source_task && <span>· {t("qFromAi", { code: q.source_task.code })}</span>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2" data-testid="q-actions">
          <Button variant="primary" onClick={() => window.print()} data-testid="q-print">
            {t("qPrint")}
          </Button>
          {canManage && (q.status === "draft" || q.status === "sent") && !editing && q.items.length > 0 && (
            <SendEmailButton kind="quotation" id={q.id} onSent={(s) => { setSentInfo(s); void reload(); }} />
          )}
          {canManage && q.status === "draft" && !editing && (
            <>
              <Button onClick={() => setEditing(true)} data-testid="q-edit">{t("qEdit")}</Button>
              <Button onClick={() => setConfirm("sent")} data-testid="q-mark-sent">{t("qMarkSent")}</Button>
            </>
          )}
          {canManage && q.status === "sent" && (
            <>
              <Button onClick={() => setConfirm("accepted")} data-testid="q-mark-accepted">{t("qMarkAccepted")}</Button>
              <Button onClick={() => setConfirm("rejected")} data-testid="q-mark-rejected">{t("qMarkRejected")}</Button>
            </>
          )}
          {canManage && (
            <Button onClick={() => void copy()} disabled={busy} data-testid="q-copy">{t("qCopy")}</Button>
          )}
          {canManage && (q.status === "draft" || q.status === "sent") && (
            <Button variant="ghost" onClick={() => setConfirm("cancelled")} data-testid="q-cancel">{t("qCancelQ")}</Button>
          )}
          {canManage && q.status === "draft" && (
            <Button variant="ghost" className="text-danger" onClick={() => setConfirm("delete")} data-testid="q-delete">{t("qDelete")}</Button>
          )}
        </div>
      </div>

      {warnings.length > 0 && (
        <div className="border border-warn bg-warn-soft p-3 text-sm print:hidden" role="status" data-testid="q-warnings">
          <p className="font-semibold">{t("qAiWarnings")}</p>
          <ul className="mt-1 grid list-disc gap-0.5 ps-5">
            {warnings.map((w) => {
              const [kind, code = "", currency = ""] = w.split(":");
              const key = kind === "unknown_service" ? "qWarnUnknown" : kind === "no_price" ? "qWarnNoPrice" : "qWarnNone";
              return <li key={w}>{t(key, { code, currency })}</li>;
            })}
          </ul>
        </div>
      )}
      {sentInfo && <SentNotice s={sentInfo} />}
      {q.status !== "draft" && <p className="text-xs text-muted print:hidden">{t("qLockedNote")}</p>}
      {q.status === "accepted" && session.can("invoices.manage") && <InvoiceQuotation q={q} />}
      {error && <p role="alert" className="text-sm text-danger print:hidden">{error}</p>}

      {editing ? (
        <Card title={t("qEditTitle")}>
          <QuotationForm quotation={q} onSaved={() => { setEditing(false); void reload(); }} onCancel={() => setEditing(false)} />
        </Card>
      ) : (
        <div className="overflow-x-auto border border-border bg-surface-2 p-2 sm:p-6 print:overflow-visible print:border-0 print:bg-transparent print:p-0">
          <QuotationDocument q={q} />
        </div>
      )}
      <EmailHistory emails={q.emails} />
      <p className="text-xs text-muted print:hidden">{t("qPrintHint")}</p>

      <ConfirmDialog
        open={confirm !== null}
        title={confirm ? confirmText[confirm][0] : ""}
        message={confirm ? confirmText[confirm][1] : ""}
        confirmLabel={confirm ? confirmText[confirm][0] : ""}
        danger={confirm === "delete" || confirm === "cancelled"}
        busy={busy}
        onConfirm={() => confirm && void run(confirm)}
        onClose={() => setConfirm(null)}
      />
    </div>
  );
}
