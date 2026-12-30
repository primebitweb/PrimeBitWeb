"use client";

import { useCallback, useState } from "react";
import { Badge, Button, Card, Skeleton } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { getOnlineStatus, type OnlineStatus } from "@/lib/api";
import { formatDateTime, type Lang } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { useSession } from "@/lib/session";

const FORM_TEXT: Record<Lang, Record<string, string>> = {
  ar: {
    name: "الاسم", email: "الإيميل", phone: "رقم الموبايل", company: "الشركة (اختياري)", service: "الخدمة اللي محتاجها",
    message: "رسالتك", send: "ابعت", sending: "جاري الإرسال…", ok: "وصلتنا رسالتك، وهنرد عليك قريب.",
    fail: "الرسالة ما وصلتش. جرّب تاني بعد شوية أو كلّمنا على الإيميل.",
  },
  en: {
    name: "Name", email: "Email", phone: "Phone", company: "Company (optional)", service: "What do you need?",
    message: "Your message", send: "Send", sending: "Sending…", ok: "Thanks! We got your message and will reply soon.",
    fail: "Your message was not sent. Please try again later or email us.",
  },
};

/** The HTML to paste into the company website: a plain form that posts to the system's public form address. */
export function formSnippet(s: OnlineStatus, lang: Lang): string {
  const x = FORM_TEXT[lang];
  const dir = lang === "ar" ? "rtl" : "ltr";
  return `<form id="pbw-contact" dir="${dir}">
  <input name="name" placeholder="${x.name}" required maxlength="120">
  <input name="email" type="email" placeholder="${x.email}" maxlength="254">
  <input name="phone" type="tel" placeholder="${x.phone}" maxlength="30">
  <input name="company" placeholder="${x.company}" maxlength="200">
  <input name="service" placeholder="${x.service}" maxlength="200">
  <textarea name="message" placeholder="${x.message}" maxlength="4000" rows="5"></textarea>
  <!-- Leave this hidden field as it is: people never fill it, spam robots do. -->
  <input name="url" tabindex="-1" autocomplete="off" aria-hidden="true" style="position:absolute;left:-9999px">
  <button type="submit">${x.send}</button>
  <p id="pbw-contact-status" role="status"></p>
</form>
<script>
document.getElementById("pbw-contact").addEventListener("submit", async function (e) {
  e.preventDefault();
  var form = e.target, status = document.getElementById("pbw-contact-status");
  var body = new URLSearchParams(new FormData(form));
  body.set("key", "${s.intake_key ?? ""}");
  body.set("page", location.href);
  status.textContent = "${x.sending}";
  try {
    var res = await fetch("${s.intake_url ?? ""}", { method: "POST", body: body });
    status.textContent = res.ok ? "${x.ok}" : "${x.fail}";
    if (res.ok) form.reset();
  } catch (err) {
    status.textContent = "${x.fail}";
  }
});
</script>`;
}

/** How the system is reached from outside this PC, and the website contact form (settings.manage). */
export function OnlineAccessCard() {
  const { t, lang } = usePrefs();
  const session = useSession();
  const can = session.can("settings.manage");
  const load = useCallback(() => (can ? getOnlineStatus() : Promise.resolve(null)), [can]);
  const { state } = useApi(load);
  const [copied, setCopied] = useState(false);
  if (!can) return null;
  return (
    <Card title={t("onTitle")} id="online-title">
      {state.kind === "loading" && <Skeleton className="h-24 w-full" />}
      {state.kind === "error" && <p role="alert" className="text-sm text-danger">{state.message}</p>}
      {state.kind === "ready" && state.data && (() => {
        const s = state.data;
        const snippet = s.intake_enabled && s.intake_url ? formSnippet(s, lang) : null;
        return (
          <div className="grid gap-4" data-testid="online-status">
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
              <dt className="text-muted">{t("onAddress")}</dt>
              <dd className="flex min-w-0 flex-wrap items-center gap-2">
                <bdi dir="ltr" className="break-all" data-testid="online-app-url">{s.app_url}</bdi>
                {s.https && s.reachable_outside ? <Badge tone="accent">{t("onOutside")}</Badge> : <Badge>{t("onThisPc")}</Badge>}
              </dd>
              <dt className="text-muted">{t("onForm")}</dt>
              <dd data-testid="online-form-state">
                {s.intake_enabled ? <Badge tone="accent">{t("onFormOn")}</Badge> : <Badge tone={s.intake_key_too_short ? "warn" : "neutral"}>{t(s.intake_key_too_short ? "onKeyShort" : "onFormOff")}</Badge>}
              </dd>
              {s.intake_enabled && (
                <>
                  <dt className="text-muted">{t("onFormUrl")}</dt>
                  <dd className="min-w-0">{s.intake_url ? <bdi dir="ltr" className="break-all" data-testid="online-intake-url">{s.intake_url}</bdi> : <span className="text-warn">{t("onFormUrlMissing")}</span>}</dd>
                  <dt className="text-muted">{t("onOrigins")}</dt>
                  <dd className="min-w-0">{s.intake_origins.length ? <bdi dir="ltr" className="break-all">{s.intake_origins.join(", ")}</bdi> : <span className="text-warn">{t("onOriginsNone")}</span>}</dd>
                  <dt className="text-muted">{t("onLimits")}</dt>
                  <dd>{t("onLimitsText", { address: s.per_address_per_hour, all: s.per_hour })}</dd>
                  <dt className="text-muted">{t("onReceived")}</dt>
                  <dd data-testid="online-received">
                    {t("onReceivedText", { count: s.received_30_days })}
                    {s.last_received_at && <span className="text-muted"> · {t("onLast", { when: formatDateTime(lang, s.last_received_at) })}</span>}
                  </dd>
                </>
              )}
            </dl>
            {!(s.https && s.reachable_outside) && <p className="border border-border bg-surface-2 p-3 text-sm">{t("onHowOutside")}</p>}
            {!s.intake_enabled && <p className="border border-border bg-surface-2 p-3 text-sm">{t("onHowForm")}</p>}
            {snippet && (
              <div className="grid gap-2">
                <p className="text-sm font-semibold">{t("onSnippet")}</p>
                <p className="text-xs text-muted">{t("onSnippetHint")}</p>
                <textarea readOnly value={snippet} rows={8} dir="ltr" className="w-full rounded-md border border-border bg-surface-2 p-2 font-mono text-xs" data-testid="online-snippet" />
                <div className="flex items-center gap-3">
                  <Button
                    onClick={() => void navigator.clipboard?.writeText(snippet).then(() => setCopied(true), () => setCopied(false))}
                    data-testid="online-copy"
                  >
                    {t("onCopy")}
                  </Button>
                  {copied && <span role="status" className="text-sm text-accent">{t("onCopied")}</span>}
                </div>
              </div>
            )}
          </div>
        );
      })()}
    </Card>
  );
}
