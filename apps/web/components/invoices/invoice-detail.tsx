"use client";

import { RecordMessages } from "@/components/messages/messages";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import { cleanAmount } from "@/components/leads/lead-form";
import { CommercialDocument, formatDay } from "@/components/quotations/quotation-document";
import { QuotationForm } from "@/components/quotations/quotation-form";
import { EmailHistory, SendEmailButton, SentNotice } from "@/components/quotations/send-email";
import { Badge, Button, Card, ConfirmDialog, ErrorBox, Field, inputClass, Skeleton, useApiErrorText, useErrorMessage } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import {
  addPayment,
  cancelInvoice,
  deleteInvoice,
  deletePayment,
  duplicateInvoice,
  getInvoice,
  type InvoiceDetail,
  type InvoiceItem,
  issueInvoice,
  PAYMENT_METHODS,
  type PaymentMethod,
  type SentInfo,
} from "@/lib/api";
import { formatDateTime, formatMoney } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

/** Draft / issued / cancelled, then how much is paid, and overdue. */
export function InvoiceStatusBadge({ i }: { i: Pick<InvoiceItem, "status" | "payment_state" | "is_overdue"> }) {
  const { t, td } = usePrefs();
  const state = i.status === "issued" ? i.payment_state ?? "unpaid" : i.status;
  const tone = { draft: "neutral", cancelled: "neutral", unpaid: "primary", partial: "warn", paid: "accent" } as const;
  return (
    <span className="inline-flex flex-wrap gap-1.5" data-testid="i-status" data-status={i.is_overdue ? "overdue" : state}>
      <Badge tone={tone[state]}>{td(`ist_${state}`, state)}</Badge>
      {i.is_overdue && <Badge tone="danger">{t("iOverdue")}</Badge>}
    </span>
  );
}

function PaymentForm({ inv, onDone }: { inv: InvoiceDetail; onDone: () => void }) {
  const { t, td, lang } = usePrefs();
  const errorText = useApiErrorText();
  const [amount, setAmount] = useState(String(Number(inv.balance)));
  const [paidOn, setPaidOn] = useState("");
  const [method, setMethod] = useState<PaymentMethod>("bank_transfer");
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await addPayment(inv.id, { amount, method, paid_on: paidOn || undefined, reference: reference.trim() || null, note: note.trim() || null });
      onDone();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }
  return (
    <form onSubmit={(e) => void save(e)} className="grid gap-3" data-testid="payment-form">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Field label={t("iPayAmount", { currency: inv.currency })} hint={t("iPayLeft", { amount: formatMoney(lang, inv.balance, inv.currency) })}>
          <input required inputMode="decimal" value={amount} onChange={(e) => setAmount(cleanAmount(e.target.value))} className={inputClass} data-testid="pay-amount" />
        </Field>
        <Field label={t("iPayDate")} hint={t("iPayDateHint")}>
          <input type="date" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} className={inputClass} />
        </Field>
        <Field label={t("iPayMethod")}>
          <select value={method} onChange={(e) => setMethod(e.target.value as PaymentMethod)} className={inputClass} data-testid="pay-method">
            {PAYMENT_METHODS.map((m) => <option key={m} value={m}>{td(`pm_${m}`, m)}</option>)}
          </select>
        </Field>
        <Field label={t("iPayReference")}>
          <input value={reference} maxLength={120} onChange={(e) => setReference(e.target.value)} className={inputClass} dir="auto" data-testid="pay-reference" />
        </Field>
      </div>
      <Field label={t("iPayNote")}>
        <input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} className={inputClass} dir="auto" />
      </Field>
      {error && <p role="alert" className="text-sm text-danger" data-testid="pay-error">{error}</p>}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={busy} data-testid="pay-save">{t("iPaySave")}</Button>
        <Button onClick={onDone} disabled={busy}>{t("cancel")}</Button>
      </div>
    </form>
  );
}

type Act = "issue" | "cancel" | "delete" | { payment: string };

export function InvoiceView({ invoiceId }: { invoiceId: string }) {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const errorText = useApiErrorText();
  const canManage = session.can("invoices.manage");
  const load = useCallback(() => getInvoice(invoiceId), [invoiceId]);
  const { state, reload } = useApi(load);
  const [editing, setEditing] = useState(false);
  const [paying, setPaying] = useState(false);
  const [sentInfo, setSentInfo] = useState<SentInfo | null>(null);
  const [confirm, setConfirm] = useState<Act | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (state.kind === "loading") return <Skeleton className="h-96 w-full" />;
  if (state.kind === "error") return <ErrorBox message={errorMessage(state)} onRetry={() => void reload()} />;
  const inv: InvoiceDetail = state.data;
  const money = (v: string) => formatMoney(lang, v, inv.currency);

  async function run(act: Act) {
    setBusy(true);
    setError(null);
    try {
      if (act === "delete") {
        await deleteInvoice(inv.id);
        router.push("/invoices");
        return;
      }
      if (act === "issue") await issueInvoice(inv.id);
      else if (act === "cancel") await cancelInvoice(inv.id);
      else await deletePayment(inv.id, act.payment);
      void reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setConfirm(null);
      setBusy(false);
    }
  }

  async function copy() {
    setBusy(true);
    try {
      const c = await duplicateInvoice(inv.id);
      router.push(`/invoices/${c.id}`);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  const customerHref = inv.customer.kind && inv.customer.id ? `/${inv.customer.kind === "lead" ? "leads" : "clients"}/${inv.customer.id}` : null;
  const dialog: [string, string] =
    confirm === "issue" ? [t("iIssue"), t("iIssueConfirm")]
    : confirm === "cancel" ? [t("iCancel"), t("iCancelConfirm")]
    : confirm === "delete" ? [t("iDelete"), t("iDeleteConfirm", { code: inv.code })]
    : confirm ? [t("iPayDelete"), t("iPayDeleteConfirm")] : ["", ""];

  return (
    <div className="grid min-w-0 gap-5">
      <div className="flex flex-wrap items-start justify-between gap-3 print:hidden">
        <div className="min-w-0">
          <Link href="/invoices" className="text-sm text-muted hover:underline">{t("iBack")}</Link>
          <h1 className="mt-1 flex flex-wrap items-center gap-2 text-2xl font-bold">
            <bdi dir="auto">{inv.title}</bdi> <bdi className="font-mono text-sm font-normal text-muted">{inv.code}</bdi>
          </h1>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted">
            <InvoiceStatusBadge i={inv} />
            {customerHref ? <Link href={customerHref} className="hover:underline"><bdi>{inv.customer.name}</bdi></Link> : <bdi>{inv.customer.name}</bdi>}
            {inv.quotation && (
              <span>
                · {t("iFromQuotation")}{" "}
                <Link href={`/quotations/${inv.quotation.id}`} className="hover:underline"><bdi dir="ltr">{inv.quotation.code}</bdi></Link>
                {inv.quotation_percent && Number(inv.quotation_percent) < 100 && <> <bdi dir="ltr">({Number(inv.quotation_percent)}%)</bdi></>}
              </span>
            )}
            {inv.issued_at && <span>· {t("iIssuedAt", { date: formatDateTime(lang, inv.issued_at) })}</span>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2" data-testid="i-actions">
          <Button variant="primary" onClick={() => window.print()} data-testid="i-print">{t("qPrint")}</Button>
          {canManage && inv.status === "draft" && !editing && (
            <>
              <Button onClick={() => setEditing(true)} data-testid="i-edit">{t("qEdit")}</Button>
              <Button onClick={() => setConfirm("issue")} data-testid="i-issue">{t("iIssue")}</Button>
            </>
          )}
          {canManage && inv.status === "issued" && (
            <SendEmailButton kind="invoice" id={inv.id} onSent={(s) => { setSentInfo(s); void reload(); }} />
          )}
          {canManage && inv.status === "issued" && Number(inv.balance) > 0 && !paying && (
            <Button onClick={() => setPaying(true)} data-testid="i-pay">{t("iRecordPayment")}</Button>
          )}
          {canManage && <Button onClick={() => void copy()} disabled={busy} data-testid="i-copy">{t("qCopy")}</Button>}
          {canManage && inv.status !== "cancelled" && inv.payments.length === 0 && (
            <Button variant="ghost" onClick={() => setConfirm("cancel")} data-testid="i-cancel">{t("iCancel")}</Button>
          )}
          {canManage && inv.status === "draft" && (
            <Button variant="ghost" className="text-danger" onClick={() => setConfirm("delete")} data-testid="i-delete">{t("iDelete")}</Button>
          )}
        </div>
      </div>

      {inv.status === "issued" && (
        <div className="grid gap-3 sm:grid-cols-3 print:hidden" data-testid="i-summary">
          {([["iTotal", inv.total], ["iPaid", inv.amount_paid], ["iBalance", inv.balance]] as const).map(([k, v]) => (
            <div key={k} className="border border-border bg-surface p-3">
              <p className="text-xs text-muted">{t(k)}</p>
              <p className="mt-1 text-lg font-bold tabular-nums"><bdi dir="ltr">{money(v)}</bdi></p>
            </div>
          ))}
        </div>
      )}
      {error && <p role="alert" className="text-sm text-danger print:hidden">{error}</p>}
      {sentInfo && <SentNotice s={sentInfo} />}
      {inv.status !== "draft" && <p className="text-xs text-muted print:hidden">{t("iLockedNote")}</p>}

      {inv.status === "issued" && Number(inv.amount_paid) < Number(inv.total) && (
        <div className="print:hidden">
          <RecordMessages target={{ invoice_id: inv.id }} kinds={["payment_reminder"]} testId="invoice-messages" />
        </div>
      )}

      {paying && (
        <Card title={t("iRecordPayment")} className="print:hidden">
          <PaymentForm inv={inv} onDone={() => { setPaying(false); void reload(); }} />
        </Card>
      )}

      {inv.payments.length > 0 && (
        <Card title={t("iPayments")} className="print:hidden">
          <ul className="grid gap-2 text-sm" data-testid="i-payments">
            {inv.payments.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2 last:border-0">
                <span className="min-w-0">
                  <bdi dir="ltr" className="font-semibold tabular-nums">{money(p.amount)}</bdi>
                  <span className="text-muted"> · {formatDay(lang, p.paid_on)} · {td(`pm_${p.method}`, p.method)}</span>
                  {p.reference && <span className="text-muted"> · <bdi>{p.reference}</bdi></span>}
                  {p.note && <span className="block text-xs text-muted" dir="auto">{p.note}</span>}
                </span>
                {canManage && (
                  <Button variant="ghost" className="h-7 px-2 text-xs text-danger" onClick={() => setConfirm({ payment: p.id })} data-testid="pay-delete">
                    {t("iPayDelete")}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {editing ? (
        <Card title={t("iEditTitle")}>
          <QuotationForm kind="invoice" quotation={inv} onSaved={() => { setEditing(false); void reload(); }} onCancel={() => setEditing(false)} />
        </Card>
      ) : (
        <div className="overflow-x-auto border border-border bg-surface-2 p-2 sm:p-6 print:overflow-visible print:border-0 print:bg-transparent print:p-0">
          <CommercialDocument d={inv} />
        </div>
      )}
      <EmailHistory emails={inv.emails} />
      <p className="text-xs text-muted print:hidden">{t("iPrintHint")}</p>

      <ConfirmDialog
        open={confirm !== null}
        title={dialog[0]}
        message={dialog[1]}
        confirmLabel={dialog[0]}
        danger={confirm !== "issue"}
        busy={busy}
        onConfirm={() => confirm && void run(confirm)}
        onClose={() => setConfirm(null)}
      />
    </div>
  );
}
