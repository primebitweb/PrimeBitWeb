"use client";

import { useCallback, useState } from "react";
import { Badge, Button, Card, Field, inputClass, Skeleton, useApiErrorText } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { EMAIL_CATEGORIES, type EmailCategory, type EmailTestResult, getEmailStatus, sendTestEmail, updateMe } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

/** Your own choice: which notifications also come by email, and to which address. */
export function EmailNotificationsCard() {
  const { t } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const me = session.status === "authenticated" ? session.me : null;
  const [cats, setCats] = useState<EmailCategory[]>(me?.email_categories ?? []);
  const [address, setAddress] = useState(me?.notification_email ?? "");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (!me) return null;
  const toggle = (c: EmailCategory) => setCats((xs) => (xs.includes(c) ? xs.filter((x) => x !== c) : [...xs, c]));
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const next = await updateMe({ email_categories: cats, notification_email: address.trim() });
      session.setMe(next);
      setMsg({ ok: true, text: t("emSaved") });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card title={t("emNotifTitle")} id="email-notif-title">
      <form onSubmit={(e) => void save(e)} className="grid gap-4" data-testid="email-notif-form">
        <p className="text-sm text-muted">{t("emNotifHint")}</p>
        <fieldset className="grid gap-2">
          <legend className="mb-1 text-sm font-semibold">{t("emWhich")}</legend>
          {EMAIL_CATEGORIES.map((c) => (
            <label key={c} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={cats.includes(c)} onChange={() => toggle(c)} data-testid={`email-cat-${c}`} />
              {t(`emCat_${c}`)}
            </label>
          ))}
        </fieldset>
        <Field label={t("emAddress")} hint={t("emAddressHint", { email: me.email })}>
          <input type="email" value={address} onChange={(e) => setAddress(e.target.value)} placeholder={me.email} className={inputClass} dir="ltr" data-testid="email-address" />
        </Field>
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" variant="primary" disabled={busy} data-testid="email-notif-save">{t("emSave")}</Button>
          {msg && <span role={msg.ok ? "status" : "alert"} className={`text-sm ${msg.ok ? "text-accent" : "text-danger"}`} data-testid="email-notif-message">{msg.text}</span>}
        </div>
      </form>
    </Card>
  );
}

/** The company's mail account (settings.manage): is it set up, send a test, the latest emails. */
export function EmailServerCard() {
  const { t, td, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const can = session.can("settings.manage");
  const load = useCallback(() => (can ? getEmailStatus() : Promise.resolve(null)), [can]);
  const { state, reload } = useApi(load);
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<EmailTestResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!can) return null;
  async function test() {
    setBusy(true);
    setResult(null);
    setError(null);
    try {
      setResult(await sendTestEmail(to.trim() || undefined));
      void reload();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card title={t("emServerTitle")} id="email-server-title">
      {state.kind === "loading" && <Skeleton className="h-24 w-full" />}
      {state.kind === "ready" && state.data && (() => {
        const s = state.data;
        return (
          <div className="grid gap-4" data-testid="email-server">
            {s.configured ? (
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
                <dt className="text-muted">{t("emFrom")}</dt>
                <dd><bdi dir="ltr">{s.from_name} &lt;{s.from_email}&gt;</bdi></dd>
                <dt className="text-muted">{t("emServer")}</dt>
                <dd><bdi dir="ltr">{s.host}:{s.port} · {s.security.toUpperCase()}</bdi></dd>
                <dt className="text-muted">{t("emPassword")}</dt>
                <dd>{s.password_set ? t("emPasswordSet") : <span className="text-danger">{t("emPasswordMissing")}</span>}</dd>
                <dt className="text-muted">{t("emCounts")}</dt>
                <dd>{t("emCountsText", { sent: s.counts.sent, queued: s.counts.queued, failed: s.counts.failed })}</dd>
              </dl>
            ) : (
              <p className="border border-warn bg-warn-soft p-3 text-sm" data-testid="email-not-configured">{t("emNotConfigured")}</p>
            )}
            <div className="flex flex-wrap items-end gap-2">
              <Field label={t("emTestTo")}>
                <input type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder={t("emTestPlaceholder")} className={`${inputClass} !w-72`} dir="ltr" data-testid="email-test-to" />
              </Field>
              <Button onClick={() => void test()} disabled={busy} data-testid="email-test-send">{busy ? t("emSending") : t("emTestSend")}</Button>
            </div>
            {result && (
              <p role={result.ok ? "status" : "alert"} className={`text-sm ${result.ok ? "text-accent" : "text-danger"}`} data-testid="email-test-result">
                {result.ok ? t("emTestOk", { to: result.to }) : `${td(`emErr_${result.code}`, result.message ?? "")}`}
              </p>
            )}
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            {s.recent.length > 0 && (
              <div>
                <p className="mb-2 text-sm font-semibold">{t("emRecent")}</p>
                <ul className="grid gap-2 text-sm" data-testid="email-recent">
                  {s.recent.map((m) => (
                    <li key={m.id} className="border-b border-border pb-2 last:border-0">
                      <span className="flex flex-wrap items-center gap-2">
                        <Badge tone={m.status === "sent" ? "accent" : m.status === "failed" ? "danger" : "neutral"}>{td(`emSt_${m.status}`, m.status)}</Badge>
                        <bdi dir="ltr">{m.to}</bdi>
                        <span className="text-xs text-muted">{formatDateTime(lang, m.sent_at ?? m.created_at)}</span>
                      </span>
                      <span className="mt-0.5 block text-xs text-muted" dir="auto">{m.subject}</span>
                      {m.error_code && <span className="block text-xs text-danger">{td(`emErr_${m.error_code}`, m.error_message ?? m.error_code)}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        );
      })()}
    </Card>
  );
}
