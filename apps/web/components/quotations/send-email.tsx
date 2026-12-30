"use client";

import Link from "next/link";
import { useState } from "react";
import { Badge, Button, Card, Dialog, Field, inputClass, Skeleton, useApiErrorText } from "@/components/ui";
import { type DocumentEmail, type EmailDraft, getEmailDraft, sendDocumentEmail, type SentInfo } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";

/**
 * Phase 11.3: send a quotation or invoice to the client. Nothing leaves before "Send now" in this dialog —
 * that click is the CEO's approval. Shows the email as the client will get it.
 */
export function SendEmailButton({ kind, id, onSent }: { kind: "quotation" | "invoice"; id: string; onSent: (s: SentInfo) => void }) {
  const { t, td } = usePrefs();
  const errorText = useApiErrorText();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<EmailDraft | null>(null);
  const [to, setTo] = useState("");
  const [cc, setCc] = useState("");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [copyMe, setCopyMe] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setOpen(true);
    setDraft(null);
    setError(null);
    try {
      const d = await getEmailDraft(kind, id);
      setDraft(d);
      setTo(d.to ?? "");
      setCc("");
      setSubject(d.subject);
      setMessage(d.message);
      setCopyMe(true);
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function send(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const ccList = cc.split(/[,;\s]+/).map((x) => x.trim()).filter(Boolean);
      const r = await sendDocumentEmail(kind, id, { to: to.trim(), cc: ccList, copy_me: copyMe, subject, message, confirm: true });
      setOpen(false);
      onSent(r.sent);
    } catch (err) {
      const code = (err as { code?: string }).code;
      setError(code && code.match(/^(auth_failed|connect_failed|timeout|tls_failed|sender_refused|recipient_refused|send_failed|smtp_not_configured)$/) ? td(`emErr_${code}`, errorText(err)) : errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button onClick={() => void start()} data-testid="send-email">{t("seButton")}</Button>
      <Dialog title={t(kind === "invoice" ? "seTitleInvoice" : "seTitleQuotation")} open={open} onClose={() => !busy && setOpen(false)} testId="send-email-dialog" wide>
        {!draft && !error && <Skeleton className="h-64 w-full" />}
        {!draft && error && <p role="alert" className="text-sm text-danger">{error}</p>}
        {draft && (
          <form onSubmit={(e) => void send(e)} className="grid gap-4">
            {!draft.configured && (
              <p className="border border-warn bg-warn-soft p-3 text-sm" data-testid="se-not-configured">
                {t("seNotConfigured")} <Link href="/settings" className="font-semibold underline">{t("navSettings")}</Link>
              </p>
            )}
            <Field label={t("seTo")} hint={draft.to ? undefined : t("seNoEmail")}>
              <input type="email" required value={to} onChange={(e) => setTo(e.target.value)} className={inputClass} dir="ltr" data-testid="se-to" />
            </Field>
            <Field label={t("seCc")} hint={t("seCcHint")}>
              <input value={cc} onChange={(e) => setCc(e.target.value)} className={inputClass} dir="ltr" data-testid="se-cc" />
            </Field>
            <Field label={t("seSubject")}>
              <input required maxLength={200} value={subject} onChange={(e) => setSubject(e.target.value)} className={inputClass} dir="auto" data-testid="se-subject" />
            </Field>
            <Field label={t("seMessage")} hint={t("seMessageHint")}>
              <textarea required maxLength={4000} rows={7} value={message} onChange={(e) => setMessage(e.target.value)} className={`${inputClass} !h-auto py-2`} dir="auto" data-testid="se-message" />
            </Field>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={copyMe} onChange={(e) => setCopyMe(e.target.checked)} data-testid="se-copy" />
              {t("seCopyMe")} <bdi dir="ltr" className="text-muted">{draft.copy_to}</bdi>
            </label>
            {draft.reply_to && (
              <p className="text-xs text-muted">
                {t("seReplyTo")} <bdi dir="ltr">{draft.reply_to}</bdi>
              </p>
            )}
            <details className="border border-border">
              <summary className="cursor-pointer px-3 py-2 text-sm font-semibold">{t("sePreview")}</summary>
              <iframe title={t("sePreview")} srcDoc={draft.html} sandbox="" className="h-96 w-full border-0 bg-white" data-testid="se-preview" />
              <p className="px-3 py-2 text-xs text-muted">{t("sePreviewHint")}</p>
            </details>
            <p className="border border-border bg-surface-2 p-3 text-sm" data-testid="se-confirm-text">
              {t("seConfirmText")}
            </p>
            {error && <p role="alert" className="text-sm text-danger" data-testid="se-error">{error}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              <Button onClick={() => setOpen(false)} disabled={busy}>{t("cancel")}</Button>
              <Button type="submit" variant="primary" disabled={busy || !to.trim()} data-testid="se-send">{busy ? t("emSending") : t("seSend")}</Button>
            </div>
          </form>
        )}
      </Dialog>
    </>
  );
}

/** Who got this document by email, and when. */
export function EmailHistory({ emails }: { emails: DocumentEmail[] }) {
  const { t, td, lang } = usePrefs();
  if (emails.length === 0) return null;
  return (
    <Card title={t("seHistory")} className="print:hidden">
      <ul className="grid gap-2 text-sm" data-testid="email-history">
        {emails.map((m, i) => (
          <li key={i} className="flex flex-wrap items-center gap-2 border-b border-border pb-2 last:border-0">
            <Badge tone={m.status === "sent" ? "accent" : m.status === "failed" ? "danger" : "neutral"}>{td(`emSt_${m.status}`, m.status)}</Badge>
            <bdi dir="ltr">{m.to}</bdi>
            {m.cc && <span className="text-xs text-muted">CC <bdi dir="ltr">{m.cc}</bdi></span>}
            <span className="text-xs text-muted">{formatDateTime(lang, m.sent_at ?? m.created_at)}</span>
            {m.error_code && <span className="block w-full text-xs text-danger">{td(`emErr_${m.error_code}`, m.error_code)}</span>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** After sending: who got it. */
export function SentNotice({ s }: { s: SentInfo }) {
  const { t } = usePrefs();
  return (
    <p role="status" className="border border-accent bg-accent-soft p-3 text-sm print:hidden" data-testid="se-sent">
      {t("seSentTo")} <bdi dir="ltr" className="font-semibold">{s.to}</bdi>
      {s.cc.length > 0 && <> · CC <bdi dir="ltr">{s.cc.join(", ")}</bdi></>}
      {s.copy_to && <> · {t("seCopyTo")} <bdi dir="ltr">{s.copy_to}</bdi></>}
    </p>
  );
}

