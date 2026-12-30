"use client";

import { useCallback, useState } from "react";
import { Badge, Button, Card, Skeleton, useApiErrorText } from "@/components/ui";
import { useApi } from "@/hooks/use-api";
import { EMAIL_CATEGORIES, type EmailCategory, updateMe } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { usePrefs } from "@/lib/prefs";
import { currentEndpoint, disablePush, enablePush, getPushConfig, pushSupport, removePushDevice, sendPushTest } from "@/lib/push";
import { useSession } from "@/lib/session";
import { playChime, setSoundOn, soundOn, unlockSound } from "@/lib/sound";

/** Notifications with sound: on this phone or PC (push), and the chime inside the system. */
export function PushCard() {
  const { t, lang } = usePrefs();
  const session = useSession();
  const errorText = useApiErrorText();
  const me = session.status === "authenticated" ? session.me : null;
  const load = useCallback(async () => {
    const [config, endpoint] = await Promise.all([getPushConfig(), currentEndpoint().catch(() => null)]);
    return { config, endpoint };
  }, []);
  const { state, reload } = useApi(load);
  const [support] = useState(() => pushSupport());
  const [cats, setCats] = useState<EmailCategory[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [sound, setSound] = useState(() => (typeof window === "undefined" ? true : soundOn()));
  if (!me) return null;

  async function run(action: () => Promise<string | void>) {
    setBusy(true);
    setMsg(null);
    try {
      const text = await action();
      if (text) setMsg({ ok: true, text });
      void reload();
    } catch (err) {
      const code = err instanceof Error ? err.message : "";
      setMsg({ ok: false, text: code === "denied" ? t("puDenied") : code === "dismissed" ? t("puDismissed") : code === "push_service" ? t("puServiceFailed") : errorText(err) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title={t("puTitle")} id="push-title">
      {state.kind === "loading" && <Skeleton className="h-24 w-full" />}
      {state.kind === "error" && <p role="alert" className="text-sm text-danger">{state.message}</p>}
      {state.kind === "ready" && (() => {
        const { config, endpoint } = state.data;
        const here = endpoint !== null && config.devices.some((d) => endpoint.endsWith(d.tail));
        const chosen = cats ?? (config.categories as EmailCategory[]);
        const toggle = (c: EmailCategory) => setCats(chosen.includes(c) ? chosen.filter((x) => x !== c) : [...chosen, c]);
        return (
          <div className="grid gap-4" data-testid="push-card">
            <p className="text-sm text-muted">{t("puHint")}</p>
            {!config.configured ? (
              <p className="border border-warn bg-warn-soft p-3 text-sm" data-testid="push-not-configured">
                {session.can("settings.manage") ? t("puNotConfiguredAdmin") : t("puNotConfigured")}
              </p>
            ) : support === "ios-home-screen" ? (
              <div className="border border-border bg-surface-2 p-3 text-sm" data-testid="push-ios-steps">
                <p className="mb-2 font-semibold">{t("puIosTitle")}</p>
                <ol className="list-decimal space-y-1 ps-5">
                  <li>{t("puIos1")}</li>
                  <li>{t("puIos2")}</li>
                  <li>{t("puIos3")}</li>
                </ol>
              </div>
            ) : support === "insecure" ? (
              <p className="border border-border bg-surface-2 p-3 text-sm">{t("puInsecure")}</p>
            ) : support === "unsupported" ? (
              <p className="border border-border bg-surface-2 p-3 text-sm">{t("puUnsupported")}</p>
            ) : (
              <div className="flex flex-wrap items-center gap-3">
                <span data-testid="push-here">{here ? <Badge tone="accent">{t("puOnHere")}</Badge> : <Badge>{t("puOffHere")}</Badge>}</span>
                {here ? (
                  <Button onClick={() => void run(async () => { await disablePush(); return t("puTurnedOff"); })} disabled={busy} data-testid="push-disable">{t("puDisable")}</Button>
                ) : (
                  <Button variant="primary" onClick={() => void run(async () => { await enablePush(config.public_key!); return t("puTurnedOn"); })} disabled={busy} data-testid="push-enable">{t("puEnable")}</Button>
                )}
              </div>
            )}
            {config.configured && config.devices.length > 0 && (
              <>
                <fieldset className="grid gap-2">
                  <legend className="mb-1 text-sm font-semibold">{t("puWhich")}</legend>
                  {EMAIL_CATEGORIES.map((c) => (
                    <label key={c} className="flex items-center gap-2 text-sm">
                      <input type="checkbox" checked={chosen.includes(c)} onChange={() => toggle(c)} data-testid={`push-cat-${c}`} />
                      {t(`emCat_${c}`)}
                    </label>
                  ))}
                </fieldset>
                <div className="flex flex-wrap gap-2">
                  <Button
                    onClick={() => void run(async () => { session.setMe(await updateMe({ push_categories: chosen })); setCats(null); return t("emSaved"); })}
                    disabled={busy || cats === null}
                    data-testid="push-save"
                  >
                    {t("emSave")}
                  </Button>
                  <Button
                    onClick={() => void run(async () => { const r = await sendPushTest(); return t("puTestDone", { sent: r.sent, devices: r.devices }); })}
                    disabled={busy}
                    data-testid="push-test"
                  >
                    {t("puTest")}
                  </Button>
                </div>
                <div>
                  <p className="mb-2 text-sm font-semibold">{t("puDevices")}</p>
                  <ul className="grid gap-2 text-sm" data-testid="push-devices">
                    {config.devices.map((d) => (
                      <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2 last:border-0">
                        <span className="min-w-0">
                          <bdi dir="ltr" className="font-semibold">{d.device ?? d.service}</bdi>
                          <span className="block text-xs text-muted">
                            {d.last_success_at ? t("puLastOk", { when: formatDateTime(lang, d.last_success_at) }) : t("puAdded", { when: formatDateTime(lang, d.created_at) })}
                            {d.failures > 0 && <span className="text-danger"> · {t("puFailures", { count: d.failures })}</span>}
                          </span>
                        </span>
                        <Button onClick={() => void run(async () => { await removePushDevice(d.id); })} disabled={busy} data-testid="push-remove">{t("puRemove")}</Button>
                      </li>
                    ))}
                  </ul>
                </div>
              </>
            )}
            <div className="flex flex-wrap items-center gap-3 border-t border-border pt-3">
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={sound} onChange={(e) => { setSound(e.target.checked); setSoundOn(e.target.checked); }} data-testid="sound-toggle" />
                {t("puSound")}
              </label>
              <Button onClick={() => { unlockSound(); playChime(); }} data-testid="sound-try">{t("puSoundTry")}</Button>
            </div>
            {msg && <p role={msg.ok ? "status" : "alert"} className={`text-sm ${msg.ok ? "text-accent" : "text-danger"}`} data-testid="push-message">{msg.text}</p>}
          </div>
        );
      })()}
    </Card>
  );
}
